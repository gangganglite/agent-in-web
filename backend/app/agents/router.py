from typing import Any

from fastapi import APIRouter, Body, Request, Response, status

from app.agents.deps import current_user, services
from app.agents.schemas import FileWrite

router = APIRouter(prefix="/api/agents")


@router.post("/import", status_code=status.HTTP_201_CREATED, tags=["agent-import"])
async def import_agent(request: Request) -> dict[str, Any]:
    return await services(request).import_agent(
        current_user(request), request.headers.get("content-type", ""), request.stream()
    )


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["agent-delete"])
async def delete_agent(request: Request, agent_id: str) -> Response:
    await services(request).delete_agent(current_user(request), agent_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{agent_id}/mcps", tags=["agent-mcps"])
async def list_mcps(request: Request, agent_id: str) -> dict[str, Any]:
    return {"mcps": await services(request).mcps.list(current_user(request), agent_id)}


@router.post("/{agent_id}/mcps", status_code=status.HTTP_201_CREATED, tags=["agent-mcps"])
async def add_mcp(request: Request, agent_id: str, body: Any = Body(...)) -> dict[str, str]:
    name = await services(request).mcps.add(current_user(request), agent_id, body)
    return {"name": name}


@router.get("/{agent_id}/mcps/status", tags=["agent-mcps"])
async def mcp_status(request: Request, agent_id: str) -> dict[str, Any]:
    return {"mcps": await services(request).mcps.statuses(current_user(request), agent_id)}


@router.patch("/{agent_id}/mcps/{name}", tags=["agent-mcps"])
async def update_mcp(
    request: Request,
    agent_id: str,
    name: str,
    body: Any = Body(...),
) -> dict[str, Any]:
    return await services(request).mcps.update(current_user(request), agent_id, name, body)


@router.delete(
    "/{agent_id}/mcps/{name}", status_code=status.HTTP_204_NO_CONTENT, tags=["agent-mcps"]
)
async def delete_mcp(request: Request, agent_id: str, name: str) -> Response:
    await services(request).mcps.delete(current_user(request), agent_id, name)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{agent_id}/mcps/{name}/secrets", tags=["agent-mcps"])
async def mcp_secrets(request: Request, agent_id: str, name: str) -> dict[str, Any]:
    return {"client": await services(request).mcps.secret(current_user(request), agent_id, name)}


@router.get("/{agent_id}/files", tags=["agent-files"])
async def list_files(request: Request, agent_id: str, path: str = "") -> dict[str, Any]:
    entries = await services(request).files.list(current_user(request), agent_id, path)
    return {"path": path, "entries": entries}


@router.get("/{agent_id}/files/content", tags=["agent-files"])
async def file_content(request: Request, agent_id: str, path: str) -> dict[str, str]:
    content = await services(request).files.read(current_user(request), agent_id, path)
    return {"path": path, "content": content}


@router.put("/{agent_id}/files/content", tags=["agent-files"])
async def save_file(request: Request, agent_id: str, path: str, body: FileWrite) -> dict[str, str]:
    await services(request).files.write(current_user(request), agent_id, path, body.content)
    return {"path": path}


@router.get("/{agent_id}/skills", tags=["agent-skills"])
async def list_skills(request: Request, agent_id: str) -> dict[str, Any]:
    return {"skills": await services(request).skills.list(current_user(request), agent_id)}


@router.get("/{agent_id}/skills/{name}", tags=["agent-skills"])
async def skill_detail(request: Request, agent_id: str, name: str) -> dict[str, str]:
    return await services(request).skills.detail(current_user(request), agent_id, name)


@router.post(
    "/{agent_id}/skills/upload", status_code=status.HTTP_201_CREATED, tags=["agent-skills"]
)
async def upload_skill(request: Request, agent_id: str, replace: bool = False) -> dict[str, str]:
    name = await services(request).skills.upload(
        current_user(request),
        agent_id,
        replace,
        request.headers.get("content-type", ""),
        request.stream(),
    )
    return {"name": name}


@router.delete(
    "/{agent_id}/skills/{name}", status_code=status.HTTP_204_NO_CONTENT, tags=["agent-skills"]
)
async def delete_skill(request: Request, agent_id: str, name: str) -> Response:
    await services(request).skills.delete(current_user(request), agent_id, name)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
