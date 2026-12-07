from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from app.agents.domain.skill_metadata import SkillMetadata


@dataclass(frozen=True)
class InstalledSkill:
    name: str
    description: str
    directory: Path


class AgentWorkspace(Protocol):
    workdir: Path

    async def list_skills(self) -> list[InstalledSkill]: ...
    async def add_skill(self, directory: Path) -> None: ...
    async def remove_skill(self, name: str) -> None: ...


class Workspaces(Protocol):
    async def get(self, user_id: str, agent_id: str) -> AgentWorkspace: ...
    async def evict(self, agent_id: str) -> None: ...
    def remove_directory(self, agent_id: str) -> None: ...
    def read_skill_metadata(self, directory: Path) -> SkillMetadata: ...
