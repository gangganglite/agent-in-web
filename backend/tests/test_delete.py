from pathlib import Path

from tests.conftest import (
    create_agent,
    create_credential,
    create_session,
    login,
    make_user_sync,
    send_and_wait,
)
from tests.support.mcp_http import HttpMcpServer
from tests.test_mcps import http_client
from tests.test_skills import skill_md, upload_payload

PASSWORD = "password123"


def test_delete_agent_removes_sessions_workspace_mcps_and_keeps_other_agent(
    app_ctx,
    fake_responses,
) -> None:
    make_user_sync(app_ctx, "user", PASSWORD)
    client = app_ctx.client
    assert login(client, "user", PASSWORD).status_code == 200
    agent_id = create_agent(client, name="to-delete")
    other_id = create_agent(client, name="to-keep")
    credential_id = create_credential(client, fake_responses.base_url)
    fake_responses.script([[{"type": "text", "text": "历史回复"}]])
    session_id = create_session(client, agent_id, credential_id)
    send_and_wait(client, agent_id, session_id)
    other_session = create_session(client, other_id, credential_id, name="other-session")

    data, files = upload_payload("s1", {"SKILL.md": skill_md("s1", "desc")})
    assert (
        client.post(f"/api/agents/{agent_id}/skills/upload", data=data, files=files).status_code
        == 201
    )
    with HttpMcpServer() as server:
        assert (
            client.post(f"/api/agents/{agent_id}/mcps", json=http_client(server.url)).status_code
            == 201
        )
    workdir = Path(app_ctx.settings.data_dir) / "workspaces" / agent_id
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "reference.txt").write_text("ref", encoding="utf-8")
    other_workdir = Path(app_ctx.settings.data_dir) / "workspaces" / other_id
    other_workdir.mkdir(parents=True, exist_ok=True)
    (other_workdir / "keep.txt").write_text("keep", encoding="utf-8")

    deleted = client.delete(f"/api/agents/{agent_id}")
    assert deleted.status_code == 204
    assert not workdir.exists()
    assert client.get(f"/api/agents/{agent_id}/mcps").status_code == 404
    agents = client.get("/api/as/agent/")
    rows = agents.json()["agents"]
    assert agent_id not in [row["id"] for row in rows]
    assert other_id in [row["id"] for row in rows]
    sessions = client.get("/api/as/sessions/", params={"agent_id": agent_id})
    assert 400 <= sessions.status_code < 500
    messages = client.get(f"/api/as/sessions/{session_id}/messages", params={"agent_id": agent_id})
    assert 400 <= messages.status_code < 500
    other_sessions = client.get("/api/as/sessions/", params={"agent_id": other_id})
    assert other_sessions.status_code == 200
    assert any(item["session"]["id"] == other_session for item in other_sessions.json()["sessions"])
    assert (other_workdir / "keep.txt").read_text(encoding="utf-8") == "keep"


def test_delete_agent_isolated_by_account(app_ctx) -> None:
    make_user_sync(app_ctx, "owner", PASSWORD)
    make_user_sync(app_ctx, "other", "password456")
    client = app_ctx.client
    assert login(client, "owner", PASSWORD).status_code == 200
    agent_id = create_agent(client)
    client.cookies.clear()
    assert login(client, "other", "password456").status_code == 200
    assert client.delete(f"/api/agents/{agent_id}").status_code == 404
    client.cookies.clear()
    assert login(client, "owner", PASSWORD).status_code == 200
    assert any(row["id"] == agent_id for row in client.get("/api/as/agent/").json()["agents"])
