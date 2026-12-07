import socket
import sys
import threading
from pathlib import Path

from fastapi.testclient import TestClient

import app.agents.infrastructure.mcp_client as mcps_module
from app.agents.domain.events import McpConfigChanged
from app.agents.infrastructure.mcp_repository import SqlMcpTransaction
from app.agents.infrastructure.workspace import AgentScopeWorkspaces
from tests.conftest import create_agent, login, make_user_sync
from tests.support.mcp_http import HTTP_MCP_SECRET, HttpMcpServer

PASSWORD = "password123"
ENV_SECRET = "AIW-TEST-MCP-ENV-SECRET-42"


def http_client(url: str, secret: str = HTTP_MCP_SECRET) -> dict:
    return {
        "name": "remote",
        "is_stateful": False,
        "mcp_config": {
            "type": "http_mcp",
            "url": url,
            "headers": {"Authorization": f"Bearer {secret}"},
        },
    }


def stdio_client(secret: str = ENV_SECRET) -> dict:
    return {
        "name": "local",
        "is_stateful": False,
        "mcp_config": {
            "type": "stdio_mcp",
            "command": sys.executable,
            "args": [str(Path(__file__).parent / "support" / "mcp_stdio_server.py")],
            "env": {"AIW_TEST_MCP_ENV": secret},
        },
    }


def setup_agent(app_ctx) -> str:
    make_user_sync(app_ctx, "user", PASSWORD)
    assert login(app_ctx.client, "user", PASSWORD).status_code == 200
    return create_agent(app_ctx.client)


def test_mcp_lifecycle_masking_status_and_secret_preserving_patch(app_ctx) -> None:
    agent_id = setup_agent(app_ctx)
    client = app_ctx.client
    with HttpMcpServer() as server:
        remote = http_client(server.url)
        created = client.post(f"/api/agents/{agent_id}/mcps", json=remote)
        assert created.status_code == 201
        duplicate = client.post(f"/api/agents/{agent_id}/mcps", json=remote)
        assert duplicate.status_code == 409
        assert duplicate.json()["detail"] == "已有名为“remote”的 MCP，请先删除或改名"

        local = stdio_client()
        created_local = client.post(f"/api/agents/{agent_id}/mcps", json=local)
        assert created_local.status_code == 201

        listed = client.get(f"/api/agents/{agent_id}/mcps")
        assert listed.status_code == 200
        assert HTTP_MCP_SECRET not in listed.text
        assert ENV_SECRET not in listed.text
        rows = listed.json()["mcps"]
        assert [row["name"] for row in rows] == ["remote", "local"]
        assert rows[0]["mcp_config"]["headers"]["Authorization"] == "••••••••"
        assert rows[1]["mcp_config"]["env"]["AIW_TEST_MCP_ENV"] == "••••••••"
        assert rows[1]["is_stateful"] is True

        secrets = client.get(f"/api/agents/{agent_id}/mcps/remote/secrets")
        assert secrets.status_code == 200
        assert HTTP_MCP_SECRET in secrets.text

        status = client.get(f"/api/agents/{agent_id}/mcps/status")
        assert status.status_code == 200
        status_rows = {row["name"]: row for row in status.json()["mcps"]}
        assert status_rows["remote"]["is_healthy"] is True
        assert status_rows["remote"]["tool_count"] == 1
        assert status_rows["local"]["is_healthy"] is True
        assert status_rows["local"]["tool_count"] == 2

        patch_body = http_client(server.url)
        patch_body["mcp_config"]["headers"]["Authorization"] = "••••••••"
        patched = client.patch(f"/api/agents/{agent_id}/mcps/remote", json=patch_body)
        assert patched.status_code == 200
        assert HTTP_MCP_SECRET not in patched.text
        assert (
            client.get(f"/api/agents/{agent_id}/mcps/remote/secrets").text.find(HTTP_MCP_SECRET)
            >= 0
        )
        status_after = client.get(f"/api/agents/{agent_id}/mcps/status")
        assert status_after.json()["mcps"][0]["is_healthy"] is True

        broken = http_client("http://127.0.0.1:9/mcp?token=query-secret")
        broken["mcp_config"]["headers"]["Authorization"] = ""
        patched_broken = client.patch(f"/api/agents/{agent_id}/mcps/remote", json=broken)
        assert patched_broken.status_code == 200
        bad_status = client.get(f"/api/agents/{agent_id}/mcps/status")
        bad_remote = {row["name"]: row for row in bad_status.json()["mcps"]}["remote"]
        assert bad_remote["is_healthy"] is False
        assert bad_remote["error"]
        assert "TaskGroup" not in bad_remote["error"]
        assert HTTP_MCP_SECRET not in bad_status.text
        assert "query-secret" not in bad_status.text

        deleted = client.delete(f"/api/agents/{agent_id}/mcps/local")
        assert deleted.status_code == 204
        rows = client.get(f"/api/agents/{agent_id}/mcps").json()["mcps"]
        assert [row["name"] for row in rows] == ["remote"]
        workdir = Path(app_ctx.settings.data_dir) / "workspaces" / agent_id
        assert not (workdir / ".mcp").exists()


class HangingTcpServer:
    def __enter__(self):
        self.socket = socket.socket()
        self.socket.bind(("127.0.0.1", 0))
        self.socket.listen()
        self.socket.settimeout(0.1)
        self.url = f"http://127.0.0.1:{self.socket.getsockname()[1]}/mcp"
        self.connections = []
        self.stopped = False
        self.thread = threading.Thread(target=self.accept_loop, daemon=True)
        self.thread.start()
        return self

    def accept_loop(self) -> None:
        while not self.stopped:
            try:
                connection, _ = self.socket.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            self.connections.append(connection)

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stopped = True
        self.socket.close()
        for connection in self.connections:
            connection.close()
        self.thread.join(timeout=1)


def test_mcp_status_timeout_is_per_item(app_ctx, monkeypatch) -> None:
    agent_id = setup_agent(app_ctx)
    client = app_ctx.client
    monkeypatch.setattr(mcps_module, "MCP_STATUS_TIMEOUT_SECONDS", 0.2)
    with HangingTcpServer() as hanging, HttpMcpServer() as server:
        hanging_client = http_client(hanging.url)
        hanging_client["name"] = "hanging"
        assert client.post(f"/api/agents/{agent_id}/mcps", json=hanging_client).status_code == 201
        assert (
            client.post(f"/api/agents/{agent_id}/mcps", json=http_client(server.url)).status_code
            == 201
        )
        response = client.get(f"/api/agents/{agent_id}/mcps/status")
        assert response.status_code == 200
        rows = response.json()["mcps"]
        assert [row["name"] for row in rows] == ["hanging", "remote"]
        assert rows[0]["is_healthy"] is False
        assert rows[0]["error"] == "连接超时"
        assert rows[1]["is_healthy"] is True
        assert rows[1]["tool_count"] == 1


def test_mcp_invalid_shapes_are_422_without_secret_leak(app_ctx) -> None:
    agent_id = setup_agent(app_ctx)
    client = app_ctx.client
    secret = "AIW-INVALID-SHAPE-SECRET"
    bodies = [
        {
            "name": "missing-type",
            "mcp_config": {
                "url": f"http://127.0.0.1/mcp?token={secret}",
                "headers": {"Authorization": secret},
            },
        },
        {
            "name": "missing-url",
            "mcp_config": {"type": "http_mcp", "headers": {"Authorization": secret}},
        },
        {"name": "bad-config", "mcp_config": secret},
    ]
    for body in bodies:
        response = client.post(f"/api/agents/{agent_id}/mcps", json=body)
        assert response.status_code == 422
        assert secret not in response.text
    response = client.post(f"/api/agents/{agent_id}/mcps", json=secret)
    assert response.status_code == 422
    assert secret not in response.text


def test_mcp_validation_and_isolation(app_ctx) -> None:
    agent_id = setup_agent(app_ctx)
    client = app_ctx.client
    invalid = client.post(f"/api/agents/{agent_id}/mcps", json={"name": "bad"})
    assert invalid.status_code == 422

    make_user_sync(app_ctx, "other", "password456")
    with HttpMcpServer() as server:
        assert (
            client.post(f"/api/agents/{agent_id}/mcps", json=http_client(server.url)).status_code
            == 201
        )
    client.cookies.clear()
    assert login(client, "other", "password456").status_code == 200
    checks = [
        client.get(f"/api/agents/{agent_id}/mcps"),
        client.post(f"/api/agents/{agent_id}/mcps", json=stdio_client()),
        client.get(f"/api/agents/{agent_id}/mcps/status"),
        client.get(f"/api/agents/{agent_id}/mcps/remote/secrets"),
        client.patch(f"/api/agents/{agent_id}/mcps/remote", json=stdio_client()),
        client.delete(f"/api/agents/{agent_id}/mcps/remote"),
    ]
    assert all(response.status_code == 404 for response in checks)


def test_mcp_tools_are_agent_scoped_and_removed_for_new_sessions(app_ctx, fake_responses) -> None:
    from tests.conftest import create_credential, create_session, send_and_wait

    agent_a = setup_agent(app_ctx)
    client = app_ctx.client
    agent_b = create_agent(client, name="agent-b")
    credential_id = create_credential(client, fake_responses.base_url)
    with HttpMcpServer() as server:
        assert (
            client.post(f"/api/agents/{agent_a}/mcps", json=http_client(server.url)).status_code
            == 201
        )
        assert client.post(f"/api/agents/{agent_a}/mcps", json=stdio_client()).status_code == 201

        session_a = create_session(client, agent_a, credential_id)
        send_and_wait(client, agent_a, session_a)
        tools_a = {tool.get("name") for tool in fake_responses.requests[-1].get("tools", [])}
        assert "mcp__remote__http_echo" in tools_a
        assert "mcp__local__stdio_echo" in tools_a

        session_b = create_session(client, agent_b, credential_id)
        send_and_wait(client, agent_b, session_b)
        tools_b = {tool.get("name") for tool in fake_responses.requests[-1].get("tools", [])}
        assert "mcp__remote__http_echo" not in tools_b
        assert "mcp__local__stdio_echo" not in tools_b

        assert client.delete(f"/api/agents/{agent_a}/mcps/local").status_code == 204
        session_a_new = create_session(client, agent_a, credential_id)
        send_and_wait(client, agent_a, session_a_new)
        tools_a_new = {tool.get("name") for tool in fake_responses.requests[-1].get("tools", [])}
        assert "mcp__remote__http_echo" in tools_a_new
        assert "mcp__local__stdio_echo" not in tools_a_new


def test_mcp_url_userinfo_is_masked_scrubbed_and_preserved(app_ctx) -> None:
    agent_id = setup_agent(app_ctx)
    client = app_ctx.client
    userinfo_secret = "AIW-TEST-USERINFO-SECRET-77"
    query_secret = "AIW-TEST-QUERY-SECRET-78"
    url = f"http://svc:{userinfo_secret}@127.0.0.1:9/mcp?token={query_secret}"
    created = client.post(f"/api/agents/{agent_id}/mcps", json=http_client(url))
    assert created.status_code == 201

    listed = client.get(f"/api/agents/{agent_id}/mcps")
    status = client.get(f"/api/agents/{agent_id}/mcps/status")
    masked_url = listed.json()["mcps"][0]["mcp_config"]["url"]
    assert masked_url == "http://••••••••@127.0.0.1:9/mcp?token=••••••••"
    assert status.json()["mcps"][0]["is_healthy"] is False
    unchanged = http_client(masked_url)
    unchanged["mcp_config"]["headers"] = {"Authorization": ""}
    patched = client.patch(f"/api/agents/{agent_id}/mcps/remote", json=unchanged)
    assert patched.status_code == 200
    for response in (created, listed, status, patched):
        for secret in (userinfo_secret, query_secret, HTTP_MCP_SECRET):
            assert secret not in response.text

    secrets = client.get(f"/api/agents/{agent_id}/mcps/remote/secrets")
    stored = secrets.json()["client"]["mcp_config"]
    assert stored["url"] == url
    assert stored["headers"] == {"Authorization": f"Bearer {HTTP_MCP_SECRET}"}

    without_userinfo = http_client("http://127.0.0.1:9/mcp")
    without_userinfo["mcp_config"]["headers"] = {"Authorization": ""}
    replaced = client.patch(f"/api/agents/{agent_id}/mcps/remote", json=without_userinfo)
    assert replaced.status_code == 200
    secrets = client.get(f"/api/agents/{agent_id}/mcps/remote/secrets")
    assert secrets.json()["client"]["mcp_config"]["url"] == "http://127.0.0.1:9/mcp"


def test_config_events_observe_committed_changes(app_ctx, monkeypatch) -> None:
    agent_id = setup_agent(app_ctx)
    client = app_ctx.client
    service = app_ctx.app.state.agent_services.mcps
    events = []

    async def on_change(event: McpConfigChanged) -> None:
        async with service.transaction() as tx:
            config = await tx.mcps.get(event.agent_id, "remote")
        events.append((event, config["mcp_config"]["url"] if config else None))

    monkeypatch.setattr(service, "on_change", on_change)
    url = f"/api/agents/{agent_id}/mcps"
    original = "http://127.0.0.1:9/mcp"
    updated = "http://127.0.0.1:9/updated"
    assert client.post(url, json=http_client(original)).status_code == 201
    assert client.patch(f"{url}/remote", json=http_client(updated)).status_code == 200
    assert client.delete(f"{url}/remote").status_code == 204
    assert events == [
        (McpConfigChanged(agent_id, "added"), original),
        (McpConfigChanged(agent_id, "updated"), updated),
        (McpConfigChanged(agent_id, "deleted"), None),
    ]


def test_config_commit_failure_rolls_back_without_event(app_ctx, monkeypatch) -> None:
    agent_id = setup_agent(app_ctx)
    service = app_ctx.app.state.agent_services.mcps
    events = []

    async def on_change(event: McpConfigChanged) -> None:
        events.append(event)

    async def fail_commit(transaction: SqlMcpTransaction) -> None:
        await transaction.db.flush()
        raise RuntimeError("injected commit failure")

    monkeypatch.setattr(service, "on_change", on_change)
    monkeypatch.setattr(SqlMcpTransaction, "commit", fail_commit)
    url = f"/api/agents/{agent_id}/mcps"
    client = TestClient(app_ctx.app, raise_server_exceptions=False)
    client.cookies.update(app_ctx.client.cookies)
    assert client.post(url, json=http_client("http://127.0.0.1:9/mcp")).status_code == 500
    assert app_ctx.client.get(url).json() == {"mcps": []}
    assert events == []


def test_refresh_failure_keeps_committed_config_and_reload_uses_it(
    app_ctx, monkeypatch, caplog
) -> None:
    agent_id = setup_agent(app_ctx)
    manager = None

    async def fail_refresh(workspaces: AgentScopeWorkspaces, agent_id: str) -> None:
        nonlocal manager
        manager = workspaces.manager
        raise RuntimeError("AIW-FAKE-REFRESH-DETAIL")

    monkeypatch.setattr(AgentScopeWorkspaces, "evict", fail_refresh)
    url = f"/api/agents/{agent_id}/mcps"
    response = app_ctx.client.post(url, json=http_client("http://127.0.0.1:9/mcp"))
    assert response.status_code == 500
    assert "AIW-FAKE-REFRESH-DETAIL" not in response.text + caplog.text
    assert [item["name"] for item in app_ctx.client.get(url).json()["mcps"]] == ["remote"]
    assert manager is not None
    assert app_ctx.client.portal is not None
    user_id = app_ctx.client.portal.call(
        app_ctx.app.state.auth_service.resolve_user_id,
        app_ctx.client.cookies["aiw_session"],
        app_ctx.clock(),
    )
    workspace = app_ctx.client.portal.call(manager.get_workspace, user_id, agent_id, "", None)
    assert [mcp.name for mcp in workspace.default_mcps] == ["remote"]
