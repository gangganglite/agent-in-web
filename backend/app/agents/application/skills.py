from collections.abc import AsyncIterable

from app.agents.application.ownership import require_agent
from app.agents.application.ports import Uploads, WorkspaceFiles
from app.agents.domain.ports import Workspaces
from app.agents.domain.repositories import AgentRepository
from app.shared.errors import Conflict, InvalidInput, NotFound


class SkillService:
    def __init__(
        self,
        agents: AgentRepository,
        workspaces: Workspaces,
        files: WorkspaceFiles,
        uploads: Uploads,
    ) -> None:
        self.agents = agents
        self.workspaces = workspaces
        self.files = files
        self.uploads = uploads

    async def list(self, user_id: str, agent_id: str) -> list[dict[str, str]]:
        await require_agent(self.agents, user_id, agent_id)
        workspace = await self.workspaces.get(user_id, agent_id)
        return [
            {"name": skill.name, "description": skill.description}
            for skill in await workspace.list_skills()
        ]

    async def detail(self, user_id: str, agent_id: str, name: str) -> dict[str, str]:
        await require_agent(self.agents, user_id, agent_id)
        workspace = await self.workspaces.get(user_id, agent_id)
        for skill in await workspace.list_skills():
            if skill.name == name:
                return {
                    "name": skill.name,
                    "description": skill.description,
                    "markdown": self.files.read_markdown(skill.directory / "SKILL.md"),
                }
        raise NotFound()

    async def upload(
        self,
        user_id: str,
        agent_id: str,
        replace: bool,
        content_type: str,
        stream: AsyncIterable[bytes],
    ) -> str:
        await require_agent(self.agents, user_id, agent_id)
        async with self.uploads.stage(content_type, stream) as (staging, _, paths):
            root = self.files.skill_root(staging, paths)
            try:
                name = self.workspaces.read_skill_metadata(root).name
            except ValueError as exc:
                raise InvalidInput(f"无法添加：{exc}") from exc
            workspace = await self.workspaces.get(user_id, agent_id)
            existing = {skill.name for skill in await workspace.list_skills()}
            if name in existing:
                if not replace:
                    raise Conflict({"code": "skill_exists", "name": name})
                await workspace.remove_skill(name)
            try:
                await workspace.add_skill(root)
            except ValueError as exc:
                raise InvalidInput(f"无法添加：{exc}") from exc
            return name

    async def delete(self, user_id: str, agent_id: str, name: str) -> None:
        await require_agent(self.agents, user_id, agent_id)
        workspace = await self.workspaces.get(user_id, agent_id)
        existing = {skill.name for skill in await workspace.list_skills()}
        if name not in existing:
            raise NotFound()
        await workspace.remove_skill(name)
