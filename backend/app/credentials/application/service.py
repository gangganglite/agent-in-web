from __future__ import annotations

from asyncio import Lock
from dataclasses import dataclass, field
from typing import Any

from app.credentials.domain.errors import StaleCredential
from app.credentials.domain.model_catalog import CatalogModel
from app.credentials.domain.models import Credential, StoredCredential
from app.credentials.domain.repositories import CredentialRepository
from app.shared.constants import MASK
from app.shared.errors import InvalidInput, NotFound


@dataclass(frozen=True)
class UpdateCredential:
    name: str | None
    api_key: str | None = field(repr=False)
    base_url: str | None
    models: list[CatalogModel]
    expected_updated_at: str | None
    provided_fields: frozenset[str]


def public_credential(record: StoredCredential) -> dict[str, Any]:
    data = record.data
    return {
        "id": record.id,
        "created_at": record.created_at.isoformat(),
        "updated_at": record.updated_at.isoformat(),
        "data": {
            "id": record.id,
            "type": "openai_credential",
            "name": data.get("name", ""),
            "base_url": data.get("base_url"),
            "organization": data.get("organization"),
            "api_key": MASK,
            "models": data.get("models", []),
        },
    }


class CredentialService:
    def __init__(self, repository: CredentialRepository, write_lock: Lock) -> None:
        self.repository = repository
        self.write_lock = write_lock

    async def owned_credential(self, user_id: str, credential_id: str) -> StoredCredential:
        record = await self.repository.get(user_id, credential_id)
        if record is None:
            raise NotFound()
        return record

    async def list(self, user_id: str) -> list[dict[str, Any]]:
        return [public_credential(record) for record in await self.repository.list(user_id)]

    async def create(self, user_id: str, credential: Credential) -> str:
        if not credential.api_key.strip():
            raise InvalidInput("密钥不能为空")
        return await self.repository.save(user_id, credential)

    async def update(
        self, user_id: str, credential_id: str, command: UpdateCredential
    ) -> dict[str, Any]:
        async with self.write_lock:
            record = await self.owned_credential(user_id, credential_id)
            fields = command.provided_fields
            if "models" in fields and not command.expected_updated_at:
                raise InvalidInput("修改模型列表需要 expected_updated_at")
            if (
                command.expected_updated_at is not None
                and command.expected_updated_at != record.updated_at.isoformat()
            ):
                raise StaleCredential()

            old = record.data
            api_key = command.api_key
            if not api_key or not api_key.strip() or api_key == MASK:
                api_key = old["api_key"]
            models = (
                command.models
                if "models" in fields
                else [CatalogModel.model_validate(model) for model in old.get("models", [])]
            )
            credential = Credential(
                id=credential_id,
                name=command.name if command.name is not None else old["name"],
                api_key=api_key,
                organization=old.get("organization"),
                base_url=command.base_url if "base_url" in fields else old.get("base_url"),
                models=models,
            )
            await self.repository.save(user_id, credential)
            return public_credential(await self.owned_credential(user_id, credential_id))

    async def delete(self, user_id: str, credential_id: str) -> None:
        async with self.write_lock:
            await self.owned_credential(user_id, credential_id)
            await self.repository.delete(user_id, credential_id)

    async def secret(self, user_id: str, credential_id: str) -> str:
        record = await self.owned_credential(user_id, credential_id)
        return record.data.get("api_key", "")
