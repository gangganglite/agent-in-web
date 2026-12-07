from __future__ import annotations

from agentscope.app.storage import CredentialRecord, StorageBase

from app.core.catalog_model import CatalogCredential
from app.credentials.domain.models import Credential, StoredCredential


def stored_credential(record: CredentialRecord) -> StoredCredential:
    return StoredCredential(record.id, record.created_at, record.updated_at, record.data)


class AgentScopeCredentials:
    def __init__(self, storage: StorageBase) -> None:
        self.storage = storage

    async def list(self, user_id: str) -> list[StoredCredential]:
        return [
            stored_credential(record) for record in await self.storage.list_credentials(user_id)
        ]

    async def get(self, user_id: str, credential_id: str) -> StoredCredential | None:
        record = await self.storage.get_credential(user_id, credential_id)
        return stored_credential(record) if record is not None else None

    async def save(self, user_id: str, credential: Credential) -> str:
        data = CatalogCredential(
            name=credential.name,
            api_key=credential.api_key,
            base_url=credential.base_url,
            models=credential.models,
            organization=credential.organization,
            **({"id": credential.id} if credential.id is not None else {}),
        )
        return await self.storage.upsert_credential(user_id, data)

    async def delete(self, user_id: str, credential_id: str) -> None:
        await self.storage.delete_credential(user_id, credential_id)
