import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial

from agentscope.mcp import MCPClient
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from opentelemetry.sdk.trace import TracerProvider

from app.agents.application.delete_agent import delete_agent
from app.agents.application.event_handlers import on_mcp_config_changed
from app.agents.application.files import FilesService
from app.agents.application.import_agent import import_agent
from app.agents.application.mcps import McpService
from app.agents.application.skills import SkillService
from app.agents.deps import AgentServices
from app.agents.infrastructure.agent_repository import AgentScopeAgents
from app.agents.infrastructure.mcp_client import (
    client_from_config,
    normalized_client,
    probe_status,
    validate_client,
)
from app.agents.infrastructure.mcp_repository import mcp_transactions
from app.agents.infrastructure.uploads import MultipartUploads
from app.agents.infrastructure.workspace import AgentScopeWorkspaces
from app.agents.infrastructure.workspace_files import LocalWorkspaceFiles
from app.auth.gate import AuthGate
from app.auth.infrastructure.factory import build_auth_service
from app.config import Settings, ensure_data_dir
from app.core.allowlist import Allowlist
from app.core.factory import build_core_app
from app.core.http_errors import application_error, sanitized_validation_error
from app.core.workspace_manager import AgentWorkspaceManager
from app.credentials.application.service import CredentialService
from app.credentials.infrastructure.repository import AgentScopeCredentials
from app.db import close_engine, init_console_db, make_engine, make_sessionmaker
from app.logging_safety import install_logging_safety
from app.observability import setup_tracing, shutdown_tracing
from app.router import fallback_router, router
from app.shared.errors import ApplicationError


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = app.state.settings
    core_app = app.state.core_app
    tracing: TracerProvider | None = None
    app.state.core_lifespan_count = 0
    try:
        tracing = setup_tracing(settings)
        ensure_data_dir(settings)
        await init_console_db(app.state.console_engine)
        async with core_app.router.lifespan_context(core_app):
            app.state.core_lifespan_count += 1
            yield
    finally:
        try:
            await close_engine(app.state.console_engine)
        finally:
            shutdown_tracing(tracing)


def build_app(settings: Settings | None = None) -> FastAPI:
    install_logging_safety()
    settings = settings or Settings()
    console_engine = make_engine(settings.data_dir)
    sessionmaker = make_sessionmaker(console_engine)
    transaction = mcp_transactions(sessionmaker)

    async def workspace_mcps(agent_id: str) -> list[MCPClient]:
        async with transaction() as tx:
            configs = await tx.mcps.list(agent_id)
        return [client_from_config(config) for config in configs]

    workspace_manager = AgentWorkspaceManager(str(settings.data_dir / "workspaces"), workspace_mcps)
    core_app = build_core_app(settings, workspace_manager)
    storage = core_app.state.storage
    agents = AgentScopeAgents(storage)
    workspaces = AgentScopeWorkspaces(workspace_manager)
    files = LocalWorkspaceFiles()
    uploads = MultipartUploads(settings.data_dir / "tmp")
    mcps = McpService(
        agents,
        transaction,
        normalized_client,
        validate_client,
        probe_status,
        partial(on_mcp_config_changed, workspaces=workspaces),
    )

    async def delete_managed_agent(user_id: str, agent_id: str) -> None:
        async with mcps.write_lock:
            await delete_agent(
                user_id,
                agent_id,
                agents,
                core_app.state.session_service.delete_session,
                workspaces,
                transaction,
            )

    agent_services = AgentServices(
        mcps=mcps,
        files=FilesService(agents, workspaces, files),
        skills=SkillService(agents, workspaces, files, uploads),
        import_agent=partial(
            import_agent,
            uploads=uploads,
            repository=agents,
            workspaces=workspaces,
            files=files,
            transaction=transaction,
            validate_client=validate_client,
        ),
        delete_agent=delete_managed_agent,
    )

    app = FastAPI(
        lifespan=lifespan,
        telemetry={"tracing": settings.otel_enabled, "operation_spans": False},
    )
    app.exception_handler(RequestValidationError)(sanitized_validation_error)
    app.exception_handler(ApplicationError)(application_error)
    app.state.settings = settings
    app.state.clock = lambda: int(time.time())
    app.state.console_engine = console_engine
    app.state.console_sessionmaker = sessionmaker
    app.state.core_app = core_app
    app.state.auth_service = build_auth_service(sessionmaker)
    app.state.credential_service = CredentialService(AgentScopeCredentials(storage), asyncio.Lock())
    app.state.agent_services = agent_services

    app.include_router(router)
    app.mount("/api/as", Allowlist(core_app))
    app.include_router(fallback_router)

    app.add_middleware(AuthGate)
    return app
