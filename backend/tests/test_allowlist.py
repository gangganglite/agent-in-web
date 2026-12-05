import re
from collections.abc import Callable
from typing import Any

import pytest
from starlette.websockets import WebSocketDisconnect

from app.core.allowlist import ALLOWED_ROUTES
from tests.conftest import AppContext, login

PASSWORD = "password-allowlist"


def _walk_included_routes(route: Any, routes: list[Any]) -> None:
    if type(route).__name__ == "_IncludedRouter":
        for child in route.original_router.routes:
            _walk_included_routes(child, routes)
        return
    routes.append(route)


def upstream_routes(core_app: Any) -> list[Any]:
    routes = []
    for route in core_app.routes:
        _walk_included_routes(route, routes)
    return routes


def normalized_path(path: str) -> str:
    return re.sub(r"\{([^}:]+):[^}]+\}", r"{\1}", path)


def route_combinations(core_app: Any) -> tuple[set[tuple[str, str]], list[Any]]:
    http_routes = []
    websocket_routes = []
    for route in upstream_routes(core_app):
        if type(route).__name__.endswith("WebSocketRoute"):
            websocket_routes.append(route)
        elif type(route).__name__ == "APIRoute":
            http_routes.append(route)
    combinations = set()
    for route in http_routes:
        for method in route.methods or set():
            if method in {"HEAD", "OPTIONS"}:
                continue
            combinations.add((method, normalized_path(route.path)))
    return combinations, websocket_routes


def concrete_path(template: str) -> str:
    parts = []
    for part in template.strip("/").split("/"):
        if part.startswith("{") and part.endswith("}"):
            parts.append("x")
        else:
            parts.append(part)
    return "/api/as/" + "/".join(parts)


def test_upstream_route_count(app_ctx: AppContext) -> None:
    combinations, websocket_routes = route_combinations(app_ctx.app.state.core_app)
    assert len(combinations) == 117
    assert len(websocket_routes) == 1


def test_every_upstream_route_is_allowed_or_blocked(
    app_ctx: AppContext, make_user: Callable[[str, str], None]
) -> None:
    make_user("allowlist-user", PASSWORD)
    client = app_ctx.client
    assert login(client, "allowlist-user", PASSWORD).status_code == 200
    combinations, _ = route_combinations(app_ctx.app.state.core_app)
    assert len(combinations) == 117

    allowed_count = 0
    blocked_count = 0
    for method, template in sorted(combinations):
        response = client.request(method, concrete_path(template))
        if (method, template) in ALLOWED_ROUTES:
            allowed_count += 1
            assert response.headers.get("x-aiw-blocked") != "1", (method, template)
        else:
            blocked_count += 1
            assert response.status_code == 404, (method, template, response.status_code)
            assert response.json() == {"detail": "Not Found"}, (method, template)
            assert response.headers.get("x-aiw-blocked") == "1", (method, template)
    assert allowed_count == len(ALLOWED_ROUTES)
    assert blocked_count == 117 - len(ALLOWED_ROUTES)


def test_mounted_upstream_app_handles_its_own_validation_errors(
    app_ctx: AppContext, make_user: Callable[[str, str], None]
) -> None:
    make_user("validation-user", PASSWORD)
    client = app_ctx.client
    assert login(client, "validation-user", PASSWORD).status_code == 200

    response = client.post("/api/as/agent/", json={"name": 123})

    assert response.status_code == 422
    error = response.json()["detail"][0]
    assert error["loc"] == ["body", "name"]
    assert error["input"] == 123


def test_workspace_status_has_no_mcp_or_secret_fields(
    app_ctx: AppContext, make_user: Callable[[str, str], None]
) -> None:
    make_user("workspace-user", PASSWORD)
    client = app_ctx.client
    assert login(client, "workspace-user", PASSWORD).status_code == 200
    agent = client.post("/api/as/agent/", json={"name": "x", "system_prompt": "y"})
    assert agent.status_code == 201
    agent_id = agent.json()["agent_id"]
    session = client.post("/api/as/sessions/", json={"agent_id": agent_id})
    assert session.status_code == 201
    session_id = session.json()["session_id"]

    response = client.get(
        "/api/as/workspace/status",
        params={"agent_id": agent_id, "session_id": session_id},
    )
    assert response.status_code == 200
    lowered = response.text.lower()
    assert "mcp" not in lowered
    assert "headers" not in lowered
    assert "env" not in lowered


def test_logged_in_unknown_api_path_is_json_404(
    app_ctx: AppContext, make_user: Callable[[str, str], None]
) -> None:
    make_user("api-user", PASSWORD)
    client = app_ctx.client
    assert login(client, "api-user", PASSWORD).status_code == 200
    response = client.get("/api/nope")
    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_upstream_websocket_is_closed_unauthenticated(app_ctx: AppContext) -> None:
    with (
        pytest.raises(WebSocketDisconnect),
        app_ctx.client.websocket_connect("/api/as/asr/realtime"),
    ):
        pass


def test_upstream_websocket_is_closed_authenticated(
    app_ctx: AppContext, make_user: Callable[[str, str], None]
) -> None:
    make_user("ws-user", PASSWORD)
    assert login(app_ctx.client, "ws-user", PASSWORD).status_code == 200
    with (
        pytest.raises(WebSocketDisconnect),
        app_ctx.client.websocket_connect("/api/as/asr/realtime"),
    ):
        pass
