from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class SkillMetadata:
    name: str
    description: str

    @classmethod
    def from_fields(cls, fields: Mapping[str, object]) -> "SkillMetadata":
        name = fields.get("name")
        if not name:
            raise ValueError("SKILL.md 缺少 name")
        description = fields.get("description")
        if not description:
            raise ValueError("SKILL.md 缺少 description")
        return cls(str(name), str(description))
