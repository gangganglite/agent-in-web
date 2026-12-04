import os
from pathlib import Path

import pytest
from agentscope.mcp import MCPClient

from app.core.workspace_manager import WORKSPACE_INSTRUCTIONS, AgentWorkspaceManager


@pytest.mark.anyio
async def test_workspace_identity_instructions_and_mcp_replacement(tmp_path: Path) -> None:
    clients: list[MCPClient] = []

    async def source(agent_id: str) -> list[MCPClient]:
        del agent_id
        return clients

    manager = AgentWorkspaceManager(str(tmp_path / "workspaces"), source)
    first = await manager.get_workspace("u", "agent-a", "session-1", "ignored")
    second = await manager.get_workspace("u", "agent-a", "session-2", None)
    assert first is second
    assert manager.workdir_of("agent-a") == os.path.join(str(tmp_path / "workspaces"), "agent-a")
    assert first.instructions == WORKSPACE_INSTRUCTIONS.format(workdir=first.workdir)
    assert "README.md" not in first.instructions

    clients.append(
        MCPClient.model_validate(
            {
                "name": "remote",
                "is_stateful": False,
                "mcp_config": {"type": "http_mcp", "url": "http://127.0.0.1:9/mcp"},
            },
        ),
    )
    await manager.evict("agent-a")
    replaced = await manager.get_workspace("u", "agent-a", "session-3", None)
    assert replaced is not first
    assert [
        client.name for client in await replaced.list_mcps(agent_id="agent-a", session_id="s")
    ] == [
        "remote",
    ]
    assert not (Path(replaced.workdir) / ".mcp").exists()
