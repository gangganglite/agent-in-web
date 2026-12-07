import logging

from app.agents.domain.errors import WorkspaceRefreshFailed
from app.agents.domain.events import McpConfigChanged
from app.agents.domain.ports import Workspaces

logger = logging.getLogger(__name__)


async def on_mcp_config_changed(event: McpConfigChanged, workspaces: Workspaces) -> None:
    try:
        await workspaces.evict(event.agent_id)
    except Exception:
        logger.error("工作区刷新失败 agent_id=%s action=%s", event.agent_id, event.action)
        raise WorkspaceRefreshFailed() from None
