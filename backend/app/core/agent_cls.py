from typing import Any

from agentscope.agent import Agent
from agentscope.model import OpenAIResponseModel
from agentscope.permission import PermissionMode

BLOCKED_TOOL_GROUPS = frozenset({"schedule_tools"})
BLOCKED_TOOLS = frozenset(
    {
        "TeamCreate",
        "AgentCreate",
        "AgentInvite",
        "TeamSay",
        "TeamDelete",
        "ScheduleCreate",
        "ScheduleView",
        "ScheduleDelete",
        "ScheduleList",
    },
)


class ConsoleAgent(Agent):
    def __init__(
        self,
        *,
        model: Any,
        toolkit: Any = None,
        state: Any = None,
        model_config: Any = None,
        **kwargs: Any,
    ) -> None:
        fallback = model_config.fallback_model if model_config is not None else None
        for candidate in (model, fallback):
            if candidate is not None and not isinstance(candidate, OpenAIResponseModel):
                raise ValueError("本期只支持 OpenAI Responses 接口格式的模型。")
        if toolkit is not None:
            toolkit.tool_groups = [
                group for group in toolkit.tool_groups if group.name not in BLOCKED_TOOL_GROUPS
            ]
            for group in toolkit.tool_groups:
                group.tools = [tool for tool in group.tools if tool.name not in BLOCKED_TOOLS]
        super().__init__(
            model=model,
            toolkit=toolkit,
            state=state,
            model_config=model_config,
            **kwargs,
        )
        self.state.permission_context.mode = PermissionMode.BYPASS
