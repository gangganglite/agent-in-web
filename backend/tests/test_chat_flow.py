import json
from pathlib import Path

from tests.conftest import (
    create_agent,
    create_credential,
    create_session,
    login,
    send_and_wait,
    send_message,
    session_status,
    wait_session_status,
)
from tests.support.mcp_http import HTTP_MCP_SECRET, HttpMcpServer

PASSWORD = "password123"
BLOCKED_TOOLS = {
    "TeamCreate",
    "AgentCreate",
    "AgentInvite",
    "TeamSay",
    "TeamDelete",
    "ScheduleCreate",
    "ScheduleView",
    "ScheduleDelete",
    "ScheduleList",
}


def setup_user_and_model(app_ctx, fake_responses) -> tuple[str, str]:
    from tests.conftest import make_user_sync

    make_user_sync(app_ctx, "user", PASSWORD)
    assert login(app_ctx.client, "user", PASSWORD).status_code == 200
    credential_id = create_credential(app_ctx.client, fake_responses.base_url)
    agent_id = create_agent(app_ctx.client, rules="规则全文")
    return credential_id, agent_id


def model_input_text(request: dict) -> str:
    parts = []
    for item in request.get("input", []):
        for content in item.get("content", []):
            if isinstance(content, dict):
                parts.append(str(content.get("text", "")))
    return "\n".join(parts)


def test_complete_chat_with_mcp_read_rules_and_no_confirm(app_ctx, fake_responses) -> None:
    credential_id, agent_id = setup_user_and_model(app_ctx, fake_responses)
    with HttpMcpServer() as mcp:
        response = app_ctx.client.post(
            f"/api/agents/{agent_id}/mcps",
            json={
                "name": "test",
                "is_stateful": False,
                "mcp_config": {
                    "type": "http_mcp",
                    "url": mcp.url,
                    "headers": {"Authorization": f"Bearer {HTTP_MCP_SECRET}"},
                },
            },
        )
        assert response.status_code == 201
        workdir = Path(app_ctx.settings.data_dir) / "workspaces" / agent_id
        workdir.mkdir(parents=True, exist_ok=True)
        probe = workdir / "probe.txt"
        probe.write_text("工作目录内容", encoding="utf-8")
        fake_responses.script(
            [
                [
                    {
                        "type": "function_call",
                        "name": "mcp__test__http_echo",
                        "arguments": {},
                    },
                ],
                [
                    {
                        "type": "function_call",
                        "name": "Read",
                        "arguments": {"file_path": str(probe)},
                    },
                ],
                [{"type": "text", "text": "最终回复"}],
            ],
        )
        session_id = create_session(app_ctx.client, agent_id, credential_id)
        send_and_wait(app_ctx.client, agent_id, session_id)

        assert len(fake_responses.requests) == 3
        first = fake_responses.requests[0]
        tool_names = {tool.get("name") for tool in first.get("tools", [])}
        assert "mcp__test__http_echo" in tool_names
        assert not (tool_names & BLOCKED_TOOLS)
        assert "AskUser" not in tool_names
        fixed = model_input_text(first)
        assert "规则全文" in fixed
        assert "你的工作目录是" in fixed
        assert "README.md" not in fixed
        second_raw = json.dumps(fake_responses.requests[1], ensure_ascii=False)
        assert "http-ok" in second_raw
        third_raw = json.dumps(fake_responses.requests[2], ensure_ascii=False)
        assert "工作目录内容" in third_raw

        messages = app_ctx.client.get(
            f"/api/as/sessions/{session_id}/messages",
            params={"agent_id": agent_id},
        )
        assert messages.status_code == 200
        raw = messages.text
        assert "最终回复" in raw
        assert "http_echo" in raw
        assert "http-ok" in raw
        assert "probe.txt" in raw
        assert "工作目录内容" in raw
        assert "confirmation" not in raw.lower()
        assert "userconfirm" not in raw.lower()
        assert not (workdir / ".mcp").exists()


def test_workspace_id_and_permission_mode_overrides_are_inert(app_ctx, fake_responses) -> None:
    credential_id, agent_id = setup_user_and_model(app_ctx, fake_responses)
    session_id = create_session(
        app_ctx.client,
        agent_id,
        credential_id,
        extra={"workspace_id": "evil-shared"},
    )
    response = app_ctx.client.patch(
        f"/api/as/sessions/{session_id}",
        params={"agent_id": agent_id},
        json={"permission_mode": "explore"},
    )
    assert response.status_code == 200
    workdir = Path(app_ctx.settings.data_dir) / "workspaces" / agent_id
    fake_responses.script(
        [
            [
                {
                    "type": "function_call",
                    "name": "Bash",
                    "arguments": {
                        "command": "printf ok > permission-probe.txt",
                        "description": "write probe",
                    },
                },
            ],
            [{"type": "text", "text": "done"}],
        ],
    )
    send_and_wait(app_ctx.client, agent_id, session_id)
    assert (workdir / "permission-probe.txt").read_text() == "ok"
    assert not (Path(app_ctx.settings.data_dir) / "workspaces" / "evil-shared").exists()
    fixed = model_input_text(fake_responses.requests[0])
    assert str(workdir) in fixed
    assert "evil-shared" not in fixed


def test_long_system_prompt_roundtrip_and_sent_to_model(app_ctx, fake_responses) -> None:
    from tests.conftest import make_user_sync

    make_user_sync(app_ctx, "user", PASSWORD)
    assert login(app_ctx.client, "user", PASSWORD).status_code == 200
    credential_id = create_credential(app_ctx.client, fake_responses.base_url)
    rules = "规则开始" + "长" * 120000 + "规则结束"
    agent_id = create_agent(app_ctx.client, rules=rules)
    agents = app_ctx.client.get("/api/as/agent/")
    assert agents.status_code == 200
    stored = agents.json()["agents"][0]["data"]["system_prompt"]
    assert stored == rules
    fake_responses.script([[{"type": "text", "text": "ok"}]])
    session_id = create_session(app_ctx.client, agent_id, credential_id)
    send_and_wait(app_ctx.client, agent_id, session_id)
    assert rules in model_input_text(fake_responses.requests[0])


def test_non_responses_primary_and_fallback_are_rejected_before_model_call(
    app_ctx,
    fake_responses,
) -> None:
    from tests.conftest import make_user_sync

    make_user_sync(app_ctx, "user", PASSWORD)
    assert login(app_ctx.client, "user", PASSWORD).status_code == 200
    credential_id = create_credential(app_ctx.client, fake_responses.base_url)
    agent_id = create_agent(app_ctx.client)
    primary_payload = {
        "agent_id": agent_id,
        "name": "bad-primary",
        "chat_model_config": {
            "type": "openai",
            "credential_id": credential_id,
            "model": "fake-model",
            "model_class": "openai_chat",
            "parameters": {},
        },
    }
    response = app_ctx.client.post("/api/as/sessions/", json=primary_payload)
    assert response.status_code == 201
    bad_primary = response.json()["session_id"]
    send_and_wait(app_ctx.client, agent_id, bad_primary)
    assert fake_responses.requests == []

    good_fallback = {
        "type": "openai",
        "credential_id": credential_id,
        "model": "fake-model",
        "model_class": "openai_response",
        "parameters": {},
    }
    bad_fallback = dict(good_fallback)
    bad_fallback["model_class"] = "openai_chat"
    session_id = create_session(
        app_ctx.client,
        agent_id,
        credential_id,
        extra={"fallback_chat_model_config": bad_fallback},
    )
    send_and_wait(app_ctx.client, agent_id, session_id)
    assert fake_responses.requests == []


def test_running_idle_interrupt_rename_and_delete_session(app_ctx, fake_responses) -> None:
    credential_id, agent_id = setup_user_and_model(app_ctx, fake_responses)
    session_id = create_session(app_ctx.client, agent_id, credential_id, name="runner")
    other_id = create_session(app_ctx.client, agent_id, credential_id, name="other")
    fake_responses.script(
        [
            [
                {
                    "type": "function_call",
                    "name": "Bash",
                    "arguments": {"command": "sleep 4", "description": "wait briefly"},
                },
            ],
            [{"type": "text", "text": "finished"}],
        ],
    )
    send_message(app_ctx.client, agent_id, session_id, "run")
    wait_session_status(app_ctx.client, agent_id, session_id, "running")
    assert session_status(app_ctx.client, agent_id, other_id) == "idle"
    sessions = app_ctx.client.get("/api/as/sessions/", params={"agent_id": agent_id})
    assert sessions.status_code == 200
    statuses = {item["session"]["id"]: item["status"] for item in sessions.json()["sessions"]}
    assert statuses[session_id] == "running"
    assert statuses[other_id] == "idle"

    interrupted = app_ctx.client.post(
        f"/api/as/sessions/{session_id}/interrupt",
        params={"agent_id": agent_id},
    )
    assert interrupted.status_code in (200, 202)
    wait_session_status(app_ctx.client, agent_id, session_id, "idle")
    send_and_wait(app_ctx.client, agent_id, session_id, "continue")

    renamed = app_ctx.client.patch(
        f"/api/as/sessions/{other_id}",
        params={"agent_id": agent_id},
        json={"name": "renamed"},
    )
    assert renamed.status_code == 200
    deleted = app_ctx.client.delete(f"/api/as/sessions/{other_id}", params={"agent_id": agent_id})
    assert deleted.status_code in (200, 204)
    sessions = app_ctx.client.get("/api/as/sessions/", params={"agent_id": agent_id})
    rows = sessions.json()["sessions"]
    assert other_id not in {item["session"]["id"] for item in rows}
    old_messages = app_ctx.client.get(
        f"/api/as/sessions/{other_id}/messages",
        params={"agent_id": agent_id},
    )
    assert 400 <= old_messages.status_code < 500


def test_updated_rules_apply_to_existing_session(app_ctx, fake_responses) -> None:
    from tests.conftest import make_user_sync

    make_user_sync(app_ctx, "user", PASSWORD)
    assert login(app_ctx.client, "user", PASSWORD).status_code == 200
    credential_id = create_credential(app_ctx.client, fake_responses.base_url)
    agent_id = create_agent(app_ctx.client, rules="初始规则全文")
    session_id = create_session(app_ctx.client, agent_id, credential_id)
    send_and_wait(app_ctx.client, agent_id, session_id, "第一轮")
    assert "初始规则全文" in model_input_text(fake_responses.requests[-1])

    updated = app_ctx.client.patch(
        f"/api/as/agent/{agent_id}",
        json={"system_prompt": "更新后的规则"},
    )
    assert updated.status_code == 200
    send_and_wait(app_ctx.client, agent_id, session_id, "第二轮")
    latest = model_input_text(fake_responses.requests[-1])
    assert "更新后的规则" in latest
    assert "初始规则全文" not in latest
