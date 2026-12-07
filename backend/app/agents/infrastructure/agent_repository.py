from __future__ import annotations

from agentscope.app.storage import AgentData, AgentRecord, StorageBase

from app.agents.domain.repositories import Agent


class AgentScopeAgents:
    def __init__(self, storage: StorageBase) -> None:
        self.storage = storage

    async def get(self, user_id: str, agent_id: str) -> Agent | None:
        record = await self.storage.get_agent(user_id, agent_id)
        return Agent(record.id, record.data.name) if record else None

    async def list(self, user_id: str) -> list[Agent]:
        return [Agent(row.id, row.data.name) for row in await self.storage.list_agents(user_id)]

    async def create(self, user_id: str, agent: Agent, rules: str) -> None:
        data = AgentData(id=agent.id, name=agent.name, system_prompt=rules)
        await self.storage.upsert_agent(
            user_id, AgentRecord(id=agent.id, user_id=user_id, data=data)
        )

    async def session_ids(self, user_id: str, agent_id: str) -> list[str]:
        return [row.id for row in await self.storage.list_sessions(user_id, agent_id)]

    async def delete(self, user_id: str, agent_id: str) -> None:
        await self.storage.delete_agent(user_id, agent_id)
