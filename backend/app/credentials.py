from typing import Any

from agentscope.credential import OpenAICredential
from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel

from app.agents.mcp_store import MASK

router = APIRouter(prefix="/api/credentials", tags=["credentials"])


class CredentialIn(BaseModel):
    name: str
    base_url: str | None = None
    api_key: str | None = None


class CredentialPatch(BaseModel):
    name: str | None = None
    base_url: str | None = None
    api_key: str | None = None


def public_credential(record: Any) -> dict[str, Any]:
    data = dict(record.data)
    data["api_key"] = MASK
    return {
        "id": record.id,
        "created_at": record.created_at.isoformat(),
        "updated_at": record.updated_at.isoformat(),
        "data": data,
    }


async def owned_credential(request: Request, credential_id: str) -> Any:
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
    if not body.api_key:
        raise HTTPException(status_code=422, detail="密钥不能为空")
    credential = OpenAICredential(
        name=body.name,
        api_key=body.api_key,
        base_url=body.base_url,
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
    record = await owned_credential(request, credential_id)
    old = dict(record.data)
    api_key = body.api_key
    if api_key in (None, "", MASK):
        api_key = old.get("api_key", "")
    name = body.name if body.name is not None else old.get("name", "")
    base_url = body.base_url if "base_url" in body.model_fields_set else old.get("base_url")
    credential = OpenAICredential(
        id=credential_id,
        name=name,
        api_key=api_key,
        base_url=base_url,
    )
    await request.app.state.storage.upsert_credential(request.scope["aiw_user_id"], credential)
    updated = await owned_credential(request, credential_id)
    return public_credential(updated)


@router.delete("/{credential_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_credential(request: Request, credential_id: str) -> Response:
    await owned_credential(request, credential_id)
    await request.app.state.storage.delete_credential(request.scope["aiw_user_id"], credential_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{credential_id}/secret")
async def credential_secret(request: Request, credential_id: str) -> dict[str, str]:
    record = await owned_credential(request, credential_id)
    return {"api_key": record.data.get("api_key", "")}
