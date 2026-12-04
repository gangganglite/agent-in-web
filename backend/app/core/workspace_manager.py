import os
from collections.abc import Awaitable, Callable

from agentscope.app.workspace_manager import LocalWorkspaceManager
from agentscope.mcp import MCPClient
from agentscope.workspace import LocalWorkspace

WORKSPACE_INSTRUCTIONS = """<workspace>
你的工作目录是 {workdir}。执行命令时的当前目录就是它，规则和技能里出现的相对路径都以它为起点。
目录下的 skills/、sessions/、data/ 由系统管理，不要修改或删除其中的内容。
</workspace>"""

McpSource = Callable[[str], Awaitable[list[MCPClient]]]


class AgentWorkspaceManager(LocalWorkspaceManager):
    def __init__(self, basedir: str, mcp_source: McpSource) -> None:
        super().__init__(basedir=basedir, default_mcps=[], skill_paths=[])
        self._mcp_source = mcp_source

    async def assign_workspace_id(self, *, user_id: str, agent_id: str, session_id: str) -> str:
        del user_id, session_id
        return agent_id

    async def get_workspace(
        self,
        user_id: str,
        agent_id: str,
        session_id: str,
        workspace_id: str | None = None,
    ) -> LocalWorkspace:
        del workspace_id
        workspace = await super().get_workspace(user_id, agent_id, session_id, agent_id)
        workspace.default_mcps = await self._mcp_source(agent_id)
        workspace.instructions = WORKSPACE_INSTRUCTIONS.format(workdir=workspace.workdir)
        return workspace

    async def evict(self, agent_id: str) -> None:
        await self.close(agent_id)

    def workdir_of(self, agent_id: str) -> str:
        return os.path.join(self._basedir, agent_id)
