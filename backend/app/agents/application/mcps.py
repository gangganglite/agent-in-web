from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from app.agents.application.ownership import require_agent
from app.agents.application.ports import McpConfigHandler, OpenMcpTransaction
from app.agents.domain.events import McpConfigChanged
from app.agents.domain.mcp_config import mask_client, merge_update
from app.agents.domain.repositories import AgentRepository, McpRepository
from app.shared.errors import Conflict, InvalidInput, NotFound


async def require_mcp(repository: McpRepository, agent_id: str, name: str) -> dict[str, Any]:
    client = await repository.get(agent_id, name)
    if client is None:
        raise NotFound()
    return client


class McpService:
    def __init__(
        self,
        agents: AgentRepository,
        transaction: OpenMcpTransaction,
        normalize: Callable[[Any], dict[str, Any]],
        validate: Callable[[dict[str, Any]], dict[str, Any]],
        probe: Callable[[dict[str, Any]], Awaitable[dict[str, Any]]],
        on_change: McpConfigHandler,
    ) -> None:
        self.agents = agents
        self.transaction = transaction
        self.normalize = normalize
        self.validate = validate
        self.probe = probe
        self.on_change = on_change
        self.write_lock = asyncio.Lock()

    async def list(self, user_id: str, agent_id: str) -> list[dict[str, Any]]:
        await require_agent(self.agents, user_id, agent_id)
        async with self.transaction() as tx:
            clients = await tx.mcps.list(agent_id)
        return [mask_client(client) for client in clients]

    async def add(self, user_id: str, agent_id: str, body: Any) -> str:
        async with self.write_lock:
            await require_agent(self.agents, user_id, agent_id)
            client = self.normalize(body)
            name = client["name"]
            async with self.transaction() as tx:
                if await tx.mcps.get(agent_id, name) is not None:
                    raise Conflict(f"已有名为“{name}”的 MCP，请先删除或改名")
                await tx.mcps.add(agent_id, client)
                await tx.commit()
            await self.on_change(McpConfigChanged(agent_id, "added"))
        return name

    async def statuses(self, user_id: str, agent_id: str) -> list[dict[str, Any]]:
        await require_agent(self.agents, user_id, agent_id)
        async with self.transaction() as tx:
            clients = await tx.mcps.list(agent_id)
        return await asyncio.gather(*(self.probe(client) for client in clients))

    async def update(self, user_id: str, agent_id: str, name: str, body: Any) -> dict[str, Any]:
        async with self.write_lock:
            await require_agent(self.agents, user_id, agent_id)
            async with self.transaction() as tx:
                stored = await require_mcp(tx.mcps, agent_id, name)
                incoming = self.normalize(body)
                if incoming["name"] != name:
                    raise InvalidInput("不支持修改 MCP 名称")
                merged = self.validate(merge_update(stored, incoming))
                if not await tx.mcps.update(agent_id, name, merged):
                    raise NotFound()
                await tx.commit()
            await self.on_change(McpConfigChanged(agent_id, "updated"))
        return mask_client(merged)

    async def delete(self, user_id: str, agent_id: str, name: str) -> None:
        async with self.write_lock:
            await require_agent(self.agents, user_id, agent_id)
            async with self.transaction() as tx:
                if not await tx.mcps.delete(agent_id, name):
                    raise NotFound()
                await tx.commit()
            await self.on_change(McpConfigChanged(agent_id, "deleted"))

    async def secret(self, user_id: str, agent_id: str, name: str) -> dict[str, Any]:
        await require_agent(self.agents, user_id, agent_id)
        async with self.transaction() as tx:
            return await require_mcp(tx.mcps, agent_id, name)
