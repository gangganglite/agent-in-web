from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.application.ports import OpenMcpTransaction
from app.agents.domain.repositories import McpRepository
from app.agents.infrastructure.models import AgentMcp


class SqlMcpRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list(self, agent_id: str) -> list[dict]:
        result = await self.db.execute(
            select(AgentMcp).where(AgentMcp.agent_id == agent_id).order_by(AgentMcp.position)
        )
        return [json.loads(row.client_json) for row in result.scalars()]

    async def get(self, agent_id: str, name: str) -> dict | None:
        row = await self.db.get(AgentMcp, (agent_id, name))
        return json.loads(row.client_json) if row else None

    async def add(self, agent_id: str, client: dict) -> None:
        result = await self.db.execute(
            select(AgentMcp.position).where(AgentMcp.agent_id == agent_id)
        )
        position = max(result.scalars(), default=-1) + 1
        self.db.add(self.row(agent_id, client, position))

    async def update(self, agent_id: str, name: str, client: dict) -> bool:
        result = await self.db.execute(
            update(AgentMcp)
            .where(AgentMcp.agent_id == agent_id, AgentMcp.name == name)
            .values(client_json=json.dumps(client, ensure_ascii=False))
        )
        return result.rowcount > 0

    async def delete(self, agent_id: str, name: str) -> bool:
        result = await self.db.execute(
            delete(AgentMcp).where(AgentMcp.agent_id == agent_id, AgentMcp.name == name)
        )
        return result.rowcount > 0

    async def replace_all(self, agent_id: str, clients: list[dict]) -> None:
        await self.delete_all(agent_id)
        self.db.add_all(
            self.row(agent_id, client, position) for position, client in enumerate(clients)
        )

    async def delete_all(self, agent_id: str) -> None:
        await self.db.execute(delete(AgentMcp).where(AgentMcp.agent_id == agent_id))

    @staticmethod
    def row(agent_id: str, client: dict, position: int) -> AgentMcp:
        return AgentMcp(
            agent_id=agent_id,
            name=client["name"],
            position=position,
            client_json=json.dumps(client, ensure_ascii=False),
        )


class SqlMcpTransaction:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.mcps: McpRepository = SqlMcpRepository(db)

    async def commit(self) -> None:
        await self.db.commit()


def mcp_transactions(sessionmaker: async_sessionmaker[AsyncSession]) -> OpenMcpTransaction:
    @asynccontextmanager
    async def open_transaction() -> AsyncIterator[SqlMcpTransaction]:
        async with sessionmaker() as db:
            yield SqlMcpTransaction(db)

    return open_transaction
