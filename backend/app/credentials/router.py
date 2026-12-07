from typing import Any

from fastapi import APIRouter, Request, Response, status

from app.credentials.schemas import CredentialIn, CredentialPatch

router = APIRouter(prefix="/api/credentials", tags=["credentials"])


@router.get("")
@router.get("/")
async def list_credentials(request: Request) -> dict[str, Any]:
    records = await request.app.state.credential_service.list(request.scope["aiw_user_id"])
    return {"credentials": records}


@router.post("", status_code=status.HTTP_201_CREATED)
@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_credential(request: Request, body: CredentialIn) -> dict[str, str]:
    credential_id = await request.app.state.credential_service.create(
        request.scope["aiw_user_id"], body.to_credential()
    )
    return {"credential_id": credential_id}


@router.patch("/{credential_id}")
async def update_credential(
    request: Request, credential_id: str, body: CredentialPatch
) -> dict[str, Any]:
    return await request.app.state.credential_service.update(
        request.scope["aiw_user_id"], credential_id, body.to_command()
    )


@router.delete("/{credential_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_credential(request: Request, credential_id: str) -> Response:
    await request.app.state.credential_service.delete(request.scope["aiw_user_id"], credential_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{credential_id}/secret")
async def credential_secret(request: Request, credential_id: str) -> dict[str, str]:
    api_key = await request.app.state.credential_service.secret(
        request.scope["aiw_user_id"], credential_id
    )
    return {"api_key": api_key}
