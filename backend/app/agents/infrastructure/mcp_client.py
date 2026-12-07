import asyncio
import contextlib
from typing import Any

from agentscope.mcp import MCPClient
from pydantic import ValidationError

from app.agents.domain.mcp_config import scrub
from app.shared.errors import InvalidInput

MCP_STATUS_TIMEOUT_SECONDS = 20


def validate_client(client: dict) -> dict:
    return MCPClient.model_validate(client).model_dump(mode="json", exclude_none=True)


def client_from_config(client: dict) -> MCPClient:
    return MCPClient.model_validate(client)


def client_from_body(body: Any) -> dict[str, Any]:
    if isinstance(body, dict) and "client" in body:
        return body["client"]
    return body


def normalized_client(body: Any) -> dict[str, Any]:
    client = client_from_body(body)
    if not isinstance(client, dict):
        raise InvalidInput("MCP 配置格式不正确")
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
        raise InvalidInput(detail) from exc


async def probe_client(stored: dict[str, Any]) -> list[dict[str, str]]:
    client = client_from_config(stored)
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
