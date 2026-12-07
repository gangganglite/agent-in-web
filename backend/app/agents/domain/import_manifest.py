import re
from pathlib import PurePosixPath
from typing import Any

from pydantic import BaseModel, Field

from app.agents.domain.errors import InvalidPath

RESERVED_TOP = frozenset({"skills", "sessions", "data", ".mcp"})
MAX_TEXT_BYTES = 2 * 1024 * 1024


class ImportManifest(BaseModel):
    name: str
    rules: bool = False
    skills: list[str] = Field(default_factory=list)
    mcps: list[dict[str, Any]] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)


def safe_relative(path: str) -> PurePosixPath:
    if not path or "\x00" in path or "\\" in path or re.match(r"^[A-Za-z]:", path):
        raise InvalidPath("路径不合法")
    rel = PurePosixPath(path)
    raw_parts = path.split("/")
    if rel.is_absolute() or any(part in ("", ".", "..") for part in raw_parts):
        raise InvalidPath("路径不合法")
    return rel
