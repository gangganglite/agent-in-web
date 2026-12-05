from typing import Any

from agentscope.app.storage import CredentialRecord
from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, field_validator

from app.agents.mcp_store import MASK
from app.core.catalog_model import CatalogCredential, ModelCatalog

router = APIRouter(prefix="/api/credentials", tags=["credentials"])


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


class CredentialPatch(CredentialFields):
    name: str | None = None
    expected_updated_at: str | None = None


def public_credential(record: CredentialRecord) -> dict[str, Any]:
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


async def owned_credential(request: Request, credential_id: str) -> CredentialRecord:
    record = await request.app.state.storage.get_credential(
        request.scope["aiw_user_id"],
        credential_id,
    )
    if record is None:
        raise HTTPException(status_code=404, detail="Not Found")
    return record


@router.get("")
@router.get("/")
async def list_credentials(request: Request) -> dict[str, Any]:
    records = await request.app.state.storage.list_credentials(request.scope["aiw_user_id"])
    return {"credentials": [public_credential(record) for record in records]}


@router.post("", status_code=status.HTTP_201_CREATED)
@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_credential(request: Request, body: CredentialIn) -> dict[str, str]:
    if not body.api_key or not body.api_key.strip():
        raise HTTPException(status_code=422, detail="密钥不能为空")
    credential = CatalogCredential(
        name=body.name,
        api_key=body.api_key,
        base_url=body.base_url,
        models=body.models,
    )
    credential_id = await request.app.state.storage.upsert_credential(
        request.scope["aiw_user_id"],
        credential,
    )
    return {"credential_id": credential_id}


@router.patch("/{credential_id}")
async def update_credential(
    request: Request,
    credential_id: str,
    body: CredentialPatch,
) -> dict[str, Any]:
    async with request.app.state.credential_write_lock:
        record = await owned_credential(request, credential_id)
        if "models" in body.model_fields_set and not body.expected_updated_at:
            raise HTTPException(status_code=422, detail="修改模型列表需要 expected_updated_at")
        if (
            body.expected_updated_at is not None
            and body.expected_updated_at != record.updated_at.isoformat()
        ):
            raise HTTPException(status_code=409, detail="凭证已被修改，请重新加载")

        old = record.data
        api_key = body.api_key
        if not api_key or not api_key.strip() or api_key == MASK:
            api_key = old["api_key"]
        credential = CatalogCredential(
            id=credential_id,
            name=body.name if body.name is not None else old["name"],
            api_key=api_key,
            organization=old.get("organization"),
            base_url=body.base_url if "base_url" in body.model_fields_set else old.get("base_url"),
            models=body.models if "models" in body.model_fields_set else old.get("models", []),
        )
        await request.app.state.storage.upsert_credential(request.scope["aiw_user_id"], credential)
        return public_credential(await owned_credential(request, credential_id))


@router.delete("/{credential_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_credential(request: Request, credential_id: str) -> Response:
    async with request.app.state.credential_write_lock:
        await owned_credential(request, credential_id)
        await request.app.state.storage.delete_credential(
            request.scope["aiw_user_id"], credential_id
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{credential_id}/secret")
async def credential_secret(request: Request, credential_id: str) -> dict[str, str]:
    record = await owned_credential(request, credential_id)
    return {"api_key": record.data.get("api_key", "")}
