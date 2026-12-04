import pytest
from agentscope.agent import ModelConfig
from agentscope.credential import OpenAICredential
from agentscope.message import TextBlock
from agentscope.model import OpenAIChatModel, OpenAIResponseModel
from agentscope.permission import PermissionMode
from agentscope.tool import FunctionTool, ToolChunk, ToolGroup, Toolkit

from app.core.agent_cls import ConsoleAgent


def response_model() -> OpenAIResponseModel:
    return OpenAIResponseModel(OpenAICredential(api_key="fake"), model="fake")


def chat_model() -> OpenAIChatModel:
    return OpenAIChatModel(OpenAICredential(api_key="fake"), model="fake")


async def noop() -> ToolChunk:
    return ToolChunk(content=[TextBlock(type="text", text="ok")])


def test_console_agent_removes_blocked_tools_and_bypasses_permission() -> None:
    blocked = FunctionTool(noop, name="TeamCreate")
    kept = FunctionTool(noop, name="Read")
    toolkit = Toolkit(
        tool_groups=[
            ToolGroup(
                name="schedule_tools",
                description="schedule",
                tools=[FunctionTool(noop, name="ScheduleCreate")],
            ),
            ToolGroup(name="team_tools", description="team", tools=[blocked, kept]),
        ],
    )
    agent = ConsoleAgent(
        name="a",
        system_prompt="rules",
        model=response_model(),
        toolkit=toolkit,
    )
    assert agent.state is not None
    assert agent.state.permission_context.mode is PermissionMode.BYPASS
    names = [tool.name for group in toolkit.tool_groups for tool in group.tools]
    assert "TeamCreate" not in names
    assert "Read" in names
    assert all(group.name != "schedule_tools" for group in toolkit.tool_groups)


def test_console_agent_rejects_non_responses_primary_model() -> None:
    with pytest.raises(ValueError, match="OpenAI Responses"):
        ConsoleAgent(name="a", system_prompt="rules", model=chat_model())


def test_console_agent_rejects_non_responses_fallback_model() -> None:
    config = ModelConfig(fallback_model=chat_model())
    with pytest.raises(ValueError, match="OpenAI Responses"):
        ConsoleAgent(
            name="a",
            system_prompt="rules",
            model=response_model(),
            model_config=config,
        )
