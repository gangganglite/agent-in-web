from agentscope.app import create_app
from agentscope.app.deps import get_current_user_id
from agentscope.app.message_bus import InMemoryMessageBus
from agentscope.app.storage import AsyncSQLAlchemyStorage
from agentscope.credential import CredentialFactory
from fastapi import FastAPI, HTTPException, Request, status

from app.config import Settings
from app.core.agent_cls import ConsoleAgent
from app.core.catalog_model import CatalogCredential
from app.core.workspace_manager import AgentWorkspaceManager
from app.observability import agent_tracing_middlewares


async def scoped_user_id(request: Request) -> str:
    user_id = request.scope.get("aiw_user_id")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="未登录",
        )
    return str(user_id)


def build_core_app(settings: Settings, workspace_manager: AgentWorkspaceManager) -> FastAPI:
    CredentialFactory.register_credential(CatalogCredential)
    storage = AsyncSQLAlchemyStorage(
        f"sqlite+aiosqlite:///{settings.data_dir / 'agentscope.db'}",
        engine_kwargs={"hide_parameters": True},
    )
    message_bus = InMemoryMessageBus()
    core_app = create_app(
        storage=storage,
        message_bus=message_bus,
        workspace_manager=workspace_manager,
        enable_scheduler=False,
        enable_channel_worker=False,
        custom_agent_cls=ConsoleAgent,
        extra_agent_middlewares=agent_tracing_middlewares(settings),
    )
    core_app.dependency_overrides[get_current_user_id] = scoped_user_id
    return core_app
