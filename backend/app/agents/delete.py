import shutil
from pathlib import Path

from fastapi import APIRouter, Request, Response, status

from app.agents.deps import owned_agent

router = APIRouter(prefix="/api/agents", tags=["agent-delete"])


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agent(request: Request, agent_id: str) -> Response:
    user_id = request.scope["aiw_user_id"]
    await owned_agent(request, agent_id)
    storage = request.app.state.storage
    session_service = request.app.state.core_app.state.session_service
    for session in await storage.list_sessions(user_id, agent_id):
        await session_service.delete_session(user_id, agent_id, session.id)
    await request.app.state.workspace_manager.evict(agent_id)
    shutil.rmtree(
        Path(request.app.state.workspace_manager.workdir_of(agent_id)), ignore_errors=True
    )
    await request.app.state.mcp_store.delete_all(agent_id)
    await storage.delete_agent(user_id, agent_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
