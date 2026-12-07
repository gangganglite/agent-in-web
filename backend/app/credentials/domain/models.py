from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.credentials.domain.model_catalog import CatalogModel


@dataclass(frozen=True)
class Credential:
    name: str
    api_key: str = field(repr=False)
    base_url: str | None
    models: list[CatalogModel]
    id: str | None = None
    organization: str | None = None


@dataclass(frozen=True)
class StoredCredential:
    id: str
    created_at: datetime
    updated_at: datetime
    data: dict[str, Any] = field(repr=False)
