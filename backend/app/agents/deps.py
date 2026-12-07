from collections.abc import AsyncIterable, Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from fastapi import Request

from app.agents.application.files import FilesService
from app.agents.application.mcps import McpService
from app.agents.application.skills import SkillService


@dataclass(frozen=True)
class AgentServices:
    mcps: McpService
    files: FilesService
    skills: SkillService
    import_agent: Callable[[str, str, AsyncIterable[bytes]], Awaitable[dict[str, Any]]]
    delete_agent: Callable[[str, str], Awaitable[None]]


def services(request: Request) -> AgentServices:
    return request.app.state.agent_services


def current_user(request: Request) -> str:
    return request.scope["aiw_user_id"]
