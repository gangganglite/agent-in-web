import shutil
from pathlib import Path

import frontmatter
from agentscope.workspace import LocalWorkspace

from app.agents.domain.ports import AgentWorkspace, InstalledSkill
from app.agents.domain.skill_metadata import SkillMetadata
from app.core.workspace_manager import AgentWorkspaceManager


class AgentScopeWorkspace:
    def __init__(self, workspace: LocalWorkspace, agent_id: str) -> None:
        self.workspace = workspace
        self.agent_id = agent_id
        self.workdir = Path(workspace.workdir)

    async def list_skills(self) -> list[InstalledSkill]:
        rows = await self.workspace.list_skills(agent_id=self.agent_id)
        return [InstalledSkill(row.name, row.description, Path(row.dir)) for row in rows]

    async def add_skill(self, directory: Path) -> None:
        await self.workspace.add_skill(str(directory), agent_id=self.agent_id)

    async def remove_skill(self, name: str) -> None:
        await self.workspace.remove_skill(name, agent_id=self.agent_id)


class AgentScopeWorkspaces:
    def __init__(self, manager: AgentWorkspaceManager) -> None:
        self.manager = manager

    async def get(self, user_id: str, agent_id: str) -> AgentWorkspace:
        workspace = await self.manager.get_workspace(user_id, agent_id, "", None)
        return AgentScopeWorkspace(workspace, agent_id)

    async def evict(self, agent_id: str) -> None:
        await self.manager.evict(agent_id)

    def remove_directory(self, agent_id: str) -> None:
        shutil.rmtree(Path(self.manager.workdir_of(agent_id)), ignore_errors=True)

    def read_skill_metadata(self, directory: Path) -> SkillMetadata:
        path = directory / "SKILL.md"
        if not path.is_file():
            raise ValueError("文件夹根目录没有 SKILL.md")
        try:
            fields = frontmatter.loads(path.read_bytes().decode("utf-8-sig"))
        except Exception as exc:
            raise ValueError("SKILL.md 缺少 name") from exc
        return SkillMetadata.from_fields(fields)
