import json
from collections.abc import Awaitable, Callable
from typing import Any

Message = dict[str, Any]
Scope = dict[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

MOUNT_PREFIX = "/api/as"

ALLOWED_ROUTES = {
    ("GET", "/agent/"),
    ("POST", "/agent/"),
    ("GET", "/agent/schema/v2"),
    ("PATCH", "/agent/{agent_id}"),
    ("GET", "/sessions/"),
    ("POST", "/sessions/"),
    ("DELETE", "/sessions/{session_id}"),
    ("PATCH", "/sessions/{session_id}"),
    ("POST", "/sessions/{session_id}/interrupt"),
    ("GET", "/sessions/{session_id}/messages"),
    ("GET", "/sessions/{session_id}/status"),
    ("GET", "/sessions/{session_id}/stream"),
    ("POST", "/chat/"),
    ("GET", "/chat/queue"),
    ("PATCH", "/chat/queue/order"),
    ("DELETE", "/chat/queue/{item_id}"),
    ("PATCH", "/chat/queue/{item_id}"),
    ("POST", "/chat/queue/{item_id}/steer"),
    ("GET", "/model/"),
    ("GET", "/background-tasks"),
    ("GET", "/background-tasks/{task_id}"),
    ("GET", "/workspace/status"),
}


def _template_matches(template: str, path: str) -> bool:
    template_parts = template.strip("/").split("/")
    path_parts = path.strip("/").split("/")
    if len(template_parts) != len(path_parts):
        return False
    for template_part, path_part in zip(template_parts, path_parts, strict=True):
        if template_part.startswith("{") and template_part.endswith("}"):
            if not path_part:
                return False
            continue
        if template_part != path_part:
            return False
    return True


def is_allowed(method: str, path: str) -> bool:
    return any(
        allowed_method == method and _template_matches(template, path)
        for allowed_method, template in ALLOWED_ROUTES
    )


async def _json_response(send: Send, status: int, body: dict[str, Any]) -> None:
    payload = json.dumps(body).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"x-aiw-blocked", b"1"),
            ],
        },
    )
    await send({"type": "http.response.body", "body": payload})


async def _close_websocket(send: Send) -> None:
    await send({"type": "websocket.close", "code": 1008})


class Allowlist:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":
            await _close_websocket(send)
            return
        root_path = scope.get("root_path", "")
        if root_path and scope["path"].startswith(root_path):
            relative = scope["path"][len(root_path) :] or "/"
        elif scope["path"].startswith(MOUNT_PREFIX):
            relative = scope["path"][len(MOUNT_PREFIX) :] or "/"
        else:
            relative = scope["path"]
        if not is_allowed(scope["method"], relative):
            await _json_response(send, 404, {"detail": "Not Found"})
            return
        await self.app(scope, receive, send)
