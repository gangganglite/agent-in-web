from app.agents.domain.repositories import AgentRepository
from app.shared.errors import NotFound


async def require_agent(repository: AgentRepository, user_id: str, agent_id: str) -> None:
    if await repository.get(user_id, agent_id) is None:
        raise NotFound()
