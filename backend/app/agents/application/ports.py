from __future__ import annotations

from collections.abc import AsyncIterable, Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any, Protocol

from app.agents.domain.events import McpConfigChanged
from app.agents.domain.repositories import McpRepository


class McpTransaction(Protocol):
    mcps: McpRepository

    async def commit(self) -> None: ...


OpenMcpTransaction = Callable[[], AbstractAsyncContextManager[McpTransaction]]
McpConfigHandler = Callable[[McpConfigChanged], Awaitable[None]]
DeleteSession = Callable[[str, str, str], Awaitable[bool]]


class Uploads(Protocol):
    def stage(
        self, content_type: str, stream: AsyncIterable[bytes]
    ) -> AbstractAsyncContextManager[tuple[Path, dict[str, Any], list[str]]]: ...


class WorkspaceFiles(Protocol):
    def list(self, workdir: Path, relative: str) -> list[dict[str, Any]]: ...
    def read(self, workdir: Path, relative: str) -> str: ...
    def write(self, workdir: Path, relative: str, content: str) -> None: ...
    def copy(self, source: Path, target: Path) -> None: ...
    def read_markdown(self, path: Path) -> str: ...
    def read_rules(self, directory: Path) -> str | None: ...
    def reference_problem(self, path: Path) -> str | None: ...
    def skill_root(self, staging: Path, paths: list[str]) -> Path: ...
