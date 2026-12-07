from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class McpConfigChanged:
    agent_id: str
    action: Literal["added", "updated", "deleted"]
