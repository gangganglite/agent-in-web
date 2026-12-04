import socket
import threading
from typing import Any

import uvicorn
from mcp.server.mcpserver import MCPServer
from starlette.responses import JSONResponse

HTTP_MCP_SECRET = "AIW-TEST-MCP-SECRET-9f3e"


class HeaderCheck:
    def __init__(self, app: Any, secret: str) -> None:
        self.app = app
        self.secret = secret

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "http":
            headers = dict(scope.get("headers") or [])
            expected = f"Bearer {self.secret}".encode()
            if headers.get(b"authorization") != expected:
                response = JSONResponse({"detail": "bad test secret"}, status_code=401)
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)


class HttpMcpServer:
    def __init__(self, secret: str = HTTP_MCP_SECRET) -> None:
        self.secret = secret
        self.url = ""
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    def __enter__(self) -> "HttpMcpServer":
        mcp_server = MCPServer("http-test")

        @mcp_server.tool()
        def http_echo() -> str:
            return "http-ok"

        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        app = mcp_server.streamable_http_app(
            streamable_http_path="/mcp",
            json_response=True,
            stateless_http=True,
        )
        wrapped = HeaderCheck(app, self.secret)
        config = uvicorn.Config(wrapped, host="127.0.0.1", port=port, log_level="error")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)
        self._thread.start()
        for _ in range(100):
            if self._server.started:
                break
            threading.Event().wait(0.02)
        self.url = f"http://127.0.0.1:{port}/mcp"
        return self

    def __exit__(self, *exc: object) -> None:
        del exc
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=3)
