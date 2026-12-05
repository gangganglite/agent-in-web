import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response

from app.agents.delete import router as delete_router
from app.agents.files import router as files_router
from app.agents.importer import router as import_router
from app.agents.mcp_store import McpStore
from app.agents.mcps import router as mcps_router
from app.agents.skills import router as skills_router
from app.auth.gate import AuthGate
from app.auth.routes import router as auth_router
from app.config import Settings, ensure_data_dir
from app.core.allowlist import Allowlist
from app.core.factory import build_core_app
from app.core.http_errors import sanitized_validation_error
from app.core.workspace_manager import AgentWorkspaceManager
from app.credentials import router as credentials_router
from app.db import close_engine, init_console_db, make_engine, make_sessionmaker
from app.logging_safety import install_logging_safety

API_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD", "TRACE"]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = app.state.settings
    ensure_data_dir(settings)
    await init_console_db(app.state.console_engine)
    core_app = app.state.core_app
    app.state.core_lifespan_count = 0
    try:
        async with core_app.router.lifespan_context(core_app):
            app.state.core_lifespan_count += 1
            yield
    finally:
        await close_engine(app.state.console_engine)


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def build_app(settings: Settings | None = None) -> FastAPI:
    install_logging_safety()
    settings = settings or Settings()
    console_engine = make_engine(settings.data_dir)
    sessionmaker = make_sessionmaker(console_engine)
    mcp_store = McpStore(sessionmaker)
    workspace_manager = AgentWorkspaceManager(
        str(settings.data_dir / "workspaces"),
        mcp_store.clients_for,
    )
    core_app = build_core_app(settings, workspace_manager)

    app = FastAPI(lifespan=lifespan)
    app.exception_handler(RequestValidationError)(sanitized_validation_error)
    app.state.settings = settings
    app.state.clock = lambda: int(time.time())
    app.state.console_engine = console_engine
    app.state.console_sessionmaker = sessionmaker
    app.state.core_app = core_app
    app.state.storage = core_app.state.storage
    app.state.credential_write_lock = asyncio.Lock()
    app.state.workspace_manager = workspace_manager
    app.state.mcp_store = mcp_store

    @app.api_route("/api/health", methods=["GET", "HEAD"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(auth_router)
    app.include_router(credentials_router)
    app.include_router(import_router)
    app.include_router(delete_router)
    app.include_router(mcps_router)
    app.include_router(files_router)
    app.include_router(skills_router)
    app.mount("/api/as", Allowlist(core_app))

    @app.api_route("/api/{path:path}", methods=API_METHODS)
    async def api_not_found(path: str) -> JSONResponse:
        del path
        return JSONResponse(status_code=404, content={"detail": "Not Found"})

    @app.get("/{path:path}")
    async def frontend_fallback(request: Request, path: str) -> Response:
        dist = request.app.state.settings.frontend_dist
        index = dist / "index.html"
        if not dist.is_dir() or not index.is_file():
            return JSONResponse(
                status_code=503,
                content={"detail": "前端尚未构建，请先在 frontend/ 下执行 pnpm build"},
            )
        root = dist.resolve()
        candidate = (dist / path).resolve()
        if path and _is_within(candidate, root) and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index)

    app.add_middleware(AuthGate)
    return app
