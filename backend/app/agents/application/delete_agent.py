from app.agents.application.ownership import require_agent
from app.agents.application.ports import DeleteSession, OpenMcpTransaction
from app.agents.domain.ports import Workspaces
from app.agents.domain.repositories import AgentRepository


async def delete_agent(
    user_id: str,
    agent_id: str,
    agents: AgentRepository,
    delete_session: DeleteSession,
    workspaces: Workspaces,
    transaction: OpenMcpTransaction,
) -> None:
    await require_agent(agents, user_id, agent_id)
    for session_id in await agents.session_ids(user_id, agent_id):
        await delete_session(user_id, agent_id, session_id)
    await workspaces.evict(agent_id)
    workspaces.remove_directory(agent_id)
    async with transaction() as tx:
        await tx.mcps.delete_all(agent_id)
        await tx.commit()
    await agents.delete(user_id, agent_id)
