import asyncio
import contextlib
from typing import Any

from agentscope.mcp import MCPClient
from fastapi import APIRouter, Body, HTTPException, Request, Response, status
from pydantic import ValidationError

from app.agents.deps import owned_agent
from app.agents.mcp_store import mask_client, merge_update, scrub, validate_client

router = APIRouter(prefix="/api/agents/{agent_id}/mcps", tags=["agent-mcps"])

MCP_STATUS_TIMEOUT_SECONDS = 20


def client_from_body(body: Any) -> dict[str, Any]:
    if isinstance(body, dict) and "client" in body:
        return body["client"]
    return body


def normalized_client(body: Any) -> dict[str, Any]:
    client = client_from_body(body)
    if not isinstance(client, dict):
        raise HTTPException(status_code=422, detail="MCP 配置格式不正确")
    client = dict(client)
    config = client.get("mcp_config")
    if isinstance(config, dict) and config.get("type") == "stdio_mcp":
        client["is_stateful"] = True
    try:
        return validate_client(client)
    except ValidationError as exc:
        reasons = []
        for error in exc.errors():
            location = ".".join(str(part) for part in error.get("loc", ()))
            reasons.append(f"{location}: {error.get('msg', 'invalid')}")
        detail = "MCP 配置格式不正确"
        if reasons:
            detail += "：" + "；".join(reasons)
        detail = scrub(detail, client)
        raise HTTPException(status_code=422, detail=detail) from exc


@router.get("")
async def list_mcps(request: Request, agent_id: str) -> dict[str, Any]:
    await owned_agent(request, agent_id)
    clients = await request.app.state.mcp_store.list(agent_id)
    return {"mcps": [mask_client(client) for client in clients]}


@router.post("", status_code=status.HTTP_201_CREATED)
async def add_mcp(request: Request, agent_id: str, body: Any = Body(...)) -> dict[str, str]:
    await owned_agent(request, agent_id)
    client = normalized_client(body)
    if await request.app.state.mcp_store.get(agent_id, client["name"]) is not None:
        raise HTTPException(
            status_code=409,
            detail=f"已有名为“{client['name']}”的 MCP，请先删除或改名",
        )
    await request.app.state.mcp_store.add(agent_id, client)
    await request.app.state.workspace_manager.evict(agent_id)
    return {"name": client["name"]}


async def probe_client(stored: dict[str, Any]) -> list[dict[str, str]]:
    client = MCPClient.model_validate(stored)
    try:
        if client.is_stateful:
            await client.connect()
        mcp_tools = await client.list_tools()
        return [{"name": tool.name, "description": tool.description} for tool in mcp_tools]
    finally:
        if client.is_stateful:
            with contextlib.suppress(Exception):
                await client.close()


def failure_reason(exc: BaseException) -> str:
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    return str(exc) or type(exc).__name__


async def probe_status(stored: dict[str, Any]) -> dict[str, Any]:
    tools: list[dict[str, str]] = []
    error = ""
    healthy = False
    try:
        tools = await asyncio.wait_for(probe_client(stored), MCP_STATUS_TIMEOUT_SECONDS)
        healthy = True
    except TimeoutError:
        error = "连接超时"
    except Exception as exc:
        error = scrub(failure_reason(exc), stored)
    return {
        "name": stored["name"],
        "is_healthy": healthy,
        "tools": tools,
        "tool_count": len(tools),
        "error": error,
    }


@router.get("/status")
async def mcp_status(request: Request, agent_id: str) -> dict[str, Any]:
    await owned_agent(request, agent_id)
    stored_clients = await request.app.state.mcp_store.list(agent_id)
    rows = await asyncio.gather(*(probe_status(stored) for stored in stored_clients))
    return {"mcps": rows}


@router.patch("/{name}")
async def update_mcp(
    request: Request,
    agent_id: str,
    name: str,
    body: Any = Body(...),
) -> dict[str, Any]:
    await owned_agent(request, agent_id)
    stored = await request.app.state.mcp_store.get(agent_id, name)
    if stored is None:
        raise HTTPException(status_code=404, detail="Not Found")
    incoming = normalized_client(body)
    if incoming["name"] != name:
        raise HTTPException(status_code=422, detail="不支持修改 MCP 名称")
    merged = validate_client(merge_update(stored, incoming))
    await request.app.state.mcp_store.update(agent_id, name, merged)
    await request.app.state.workspace_manager.evict(agent_id)
    return mask_client(merged)


@router.delete("/{name}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_mcp(request: Request, agent_id: str, name: str) -> Response:
    await owned_agent(request, agent_id)
    if await request.app.state.mcp_store.get(agent_id, name) is None:
        raise HTTPException(status_code=404, detail="Not Found")
    await request.app.state.mcp_store.delete(agent_id, name)
    await request.app.state.workspace_manager.evict(agent_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{name}/secrets")
async def mcp_secrets(request: Request, agent_id: str, name: str) -> dict[str, Any]:
    await owned_agent(request, agent_id)
    client = await request.app.state.mcp_store.get(agent_id, name)
    if client is None:
        raise HTTPException(status_code=404, detail="Not Found")
    return {"client": client}
