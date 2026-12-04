import json
from collections.abc import Awaitable, Callable
from typing import Any

from app.auth.service import COOKIE_NAME, resolve_user_id

Message = dict[str, Any]
Scope = dict[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

PUBLIC_API = {
    ("POST", "/api/auth/login"),
    ("GET", "/api/health"),
    ("HEAD", "/api/health"),
}


def read_cookie(scope: Scope, name: str) -> str | None:
    headers = scope.get("headers", [])
    for key, value in headers:
        if key.lower() != b"cookie":
            continue
        for part in value.decode("latin-1").split(";"):
            cookie_name, separator, cookie_value = part.strip().partition("=")
            if separator and cookie_name == name:
                return cookie_value
    return None


async def json_response(
    receive: Receive,
    send: Send,
    status: int,
    body: dict[str, Any],
) -> None:
    del receive
    payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [(b"content-type", b"application/json")],
        },
    )
    await send({"type": "http.response.body", "body": payload})


class AuthGate:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return
        if (scope["method"], scope["path"]) in PUBLIC_API:
            await self.app(scope, receive, send)
            return
        outer_app = scope["app"]
        token = read_cookie(scope, COOKIE_NAME)
        async with outer_app.state.console_sessionmaker() as db:
            user_id = await resolve_user_id(db, token, outer_app.state.clock())
        if user_id is None:
            await json_response(receive, send, 401, {"detail": "未登录"})
            return
        scope["aiw_user_id"] = user_id
        await self.app(scope, receive, send)
