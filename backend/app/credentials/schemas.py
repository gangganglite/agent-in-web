from pydantic import BaseModel, Field, field_validator

from app.credentials.application.service import UpdateCredential
from app.credentials.domain.model_catalog import ModelCatalog
from app.credentials.domain.models import Credential


class CredentialFields(BaseModel):
    base_url: str | None = None
    api_key: str | None = Field(default=None, repr=False)
    models: ModelCatalog = Field(default_factory=list)

    @field_validator("base_url")
    @classmethod
    def normalize_url(cls, value: str | None) -> str | None:
        return (value or "").strip() or None


class CredentialIn(CredentialFields):
    name: str

    def to_credential(self) -> Credential:
        return Credential(self.name, self.api_key or "", self.base_url, self.models)


class CredentialPatch(CredentialFields):
    name: str | None = None
    expected_updated_at: str | None = None

    def to_command(self) -> UpdateCredential:
        return UpdateCredential(
            self.name,
            self.api_key,
            self.base_url,
            self.models,
            self.expected_updated_at,
            frozenset(self.model_fields_set),
        )
