from pathlib import Path
from typing import Any

from app.agents.application.ownership import require_agent
from app.agents.application.ports import WorkspaceFiles
from app.agents.domain.ports import Workspaces
from app.agents.domain.repositories import AgentRepository


class FilesService:
    def __init__(
        self, agents: AgentRepository, workspaces: Workspaces, files: WorkspaceFiles
    ) -> None:
        self.agents = agents
        self.workspaces = workspaces
        self.files = files

    async def workdir(self, user_id: str, agent_id: str) -> Path:
        await require_agent(self.agents, user_id, agent_id)
        return (await self.workspaces.get(user_id, agent_id)).workdir

    async def list(self, user_id: str, agent_id: str, path: str) -> list[dict[str, Any]]:
        return self.files.list(await self.workdir(user_id, agent_id), path)

    async def read(self, user_id: str, agent_id: str, path: str) -> str:
        return self.files.read(await self.workdir(user_id, agent_id), path)

    async def write(self, user_id: str, agent_id: str, path: str, content: str) -> None:
        self.files.write(await self.workdir(user_id, agent_id), path, content)
