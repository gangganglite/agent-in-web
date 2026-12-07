import contextlib
import logging
import os
from pathlib import Path

from tests.conftest import (
    create_agent,
    create_credential,
    create_session,
    login,
    make_user_sync,
    send_and_wait,
)
from tests.support.mcp_http import HTTP_MCP_SECRET, HttpMcpServer
from tests.test_mcps import stdio_client

PASSWORD = "password123"
MODEL_SECRET = "AIW-TEST-MODEL-SECRET-9a"
ENV_SECRET = "AIW-TEST-ENV-SECRET-7b"
QUERY_SECRET = "AIW-TEST-QUERY-SECRET-5c"
ALL_SECRETS = [MODEL_SECRET, HTTP_MCP_SECRET, ENV_SECRET, QUERY_SECRET]


def test_secrets_do_not_leak_to_responses_logs_or_workspace(
    app_ctx, fake_responses, capsys, caplog
) -> None:
    caplog.set_level(logging.DEBUG)
    caplog.set_level(logging.DEBUG, logger="agentscope")
    make_user_sync(app_ctx, "user", PASSWORD)
    client = app_ctx.client
    assert login(client, "user", PASSWORD).status_code == 200
    responses = []

    with HttpMcpServer() as server:
        credential_id = create_credential(client, fake_responses.base_url, MODEL_SECRET)
        agent_id = create_agent(client, rules="密钥流程规则")
        url = f"{server.url}?token={QUERY_SECRET}"
        mcp = {
            "name": "remote",
            "is_stateful": False,
            "mcp_config": {
                "type": "http_mcp",
                "url": url,
                "headers": {"Authorization": f"Bearer {HTTP_MCP_SECRET}"},
            },
        }
        responses.append(client.post(f"/api/agents/{agent_id}/mcps", json=mcp))
        responses.append(client.post(f"/api/agents/{agent_id}/mcps", json=stdio_client(ENV_SECRET)))
        masked_list = client.get(f"/api/agents/{agent_id}/mcps")
        responses.append(masked_list)
        assert "token=••••••••" in masked_list.text
        responses.append(client.get("/api/credentials"))
        invalid = client.post(
            "/api/credentials",
            json={
                "name": "invalid",
                "api_key": MODEL_SECRET,
                "models": [{"id": "duplicate"}, {"id": "duplicate"}],
            },
        )
        assert invalid.status_code == 422
        responses.append(invalid)

        patch = {
            "name": "remote",
            "is_stateful": False,
            "mcp_config": {
                "type": "http_mcp",
                "url": f"{server.url}?token=••••••••",
                "headers": {"Authorization": ""},
            },
        }
        responses.append(client.patch(f"/api/agents/{agent_id}/mcps/remote", json=patch))
        healthy = client.get(f"/api/agents/{agent_id}/mcps/status")
        responses.append(healthy)
        assert healthy.json()["mcps"][0]["is_healthy"] is True

        session_id = create_session(client, agent_id, credential_id)
        fake_responses.script([[{"type": "text", "text": "普通回复"}]])
        send_and_wait(client, agent_id, session_id)
        responses.append(
            client.get(f"/api/as/sessions/{session_id}/messages", params={"agent_id": agent_id}),
        )
        responses.append(client.get("/api/as/agent/"))
        responses.append(
            client.get(
                "/api/as/workspace/status",
                params={"agent_id": agent_id, "session_id": session_id},
            ),
        )
        responses.append(client.get("/api/as/model/"))
        responses.append(client.get("/api/as/background-tasks"))

        broken = {
            "name": "remote",
            "is_stateful": False,
            "mcp_config": {
                "type": "http_mcp",
                "url": f"{server.url}-unavailable?token=••••••••",
                "headers": {"Authorization": "••••••••"},
            },
        }
        responses.append(client.patch(f"/api/agents/{agent_id}/mcps/remote", json=broken))
        failed_status = client.get(f"/api/agents/{agent_id}/mcps/status")
        responses.append(failed_status)
        assert failed_status.json()["mcps"][0]["is_healthy"] is False

        broken_session = create_session(client, agent_id, credential_id, name="broken-mcp")
        send_and_wait(client, agent_id, broken_session, "MCP 失败时继续")
        responses.append(
            client.get(
                f"/api/as/sessions/{broken_session}/messages",
                params={"agent_id": agent_id},
            ),
        )

        secret_response = client.get(f"/api/credentials/{credential_id}/secret")
        assert MODEL_SECRET in secret_response.text
        mcp_secret_response = client.get(f"/api/agents/{agent_id}/mcps/remote/secrets")
        assert HTTP_MCP_SECRET in mcp_secret_response.text

        client.cookies.clear()
        assert client.get(f"/api/credentials/{credential_id}/secret").status_code == 401
        assert client.get(f"/api/agents/{agent_id}/mcps/remote/secrets").status_code == 401

        combined_responses = "\n".join(response.text for response in responses)
        combined_responses += str(fake_responses.requests)
        for secret in ALL_SECRETS:
            assert secret not in combined_responses

        workspace_root = Path(app_ctx.settings.data_dir) / "workspaces"
        workspace_text = []
        for root, _, files in os.walk(workspace_root):
            for filename in files:
                path = Path(root) / filename
                with contextlib.suppress(OSError):
                    workspace_text.append(path.read_bytes().decode("utf-8", errors="ignore"))
        combined_workspace = "\n".join(workspace_text)
        for secret in ALL_SECRETS:
            assert secret not in combined_workspace

        captured = capsys.readouterr()
        combined_logs = captured.out + captured.err
        combined_logs += "\n".join(caplog.handler.format(record) for record in caplog.records)
        for secret in ALL_SECRETS:
            assert secret not in combined_logs
