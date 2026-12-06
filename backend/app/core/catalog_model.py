from __future__ import annotations

from collections.abc import Iterable
from typing import Annotated, Literal

from agentscope.credential import OpenAICredential
from agentscope.model import ModelCard, OpenAIResponseModel
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    ValidationInfo,
    field_validator,
)

NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
TokenCount = Annotated[int, Field(strict=True, gt=0, le=2**53 - 1)]


def require_unique(values: Iterable[str], field: str) -> None:
    seen = set()
    for index, value in enumerate(values):
        if value in seen:
            raise ValidationError.from_exception_data(
                "模型目录",
                [
                    {
                        "type": "value_error",
                        "loc": (index, field),
                        "input": None,
                        "ctx": {"error": ValueError("不能重复")},
                    }
                ],
            )
        seen.add(value)


class ReasoningLevel(BaseModel):
    key: NonEmptyText
    api_value: NonEmptyText

    @field_validator("api_value")
    @classmethod
    def check_off(cls, value: str, info: ValidationInfo) -> str:
        if info.data.get("key") == "off" and value != "none":
            raise ValueError("off 档的 API 值必须为 none")
        return value


class CatalogModel(BaseModel):
    id: NonEmptyText
    label: str | None = None
    context_size: TokenCount | None = None
    output_size: TokenCount | None = None
    image_input: bool = Field(default=False, strict=True)
    reasoning_levels: Annotated[list[ReasoningLevel], Field(min_length=1)] | None = None

    @field_validator("output_size")
    @classmethod
    def check_output_size(cls, value: int | None, info: ValidationInfo) -> int | None:
        context_size = info.data.get("context_size")
        if value is not None and context_size is not None and value > context_size:
            raise ValueError("最大输出不能超过上下文窗口")
        return value

    @field_validator("reasoning_levels")
    @classmethod
    def check_levels(cls, levels: list[ReasoningLevel] | None) -> list[ReasoningLevel] | None:
        if levels is not None:
            require_unique((level.key for level in levels), "key")
            require_unique((level.api_value for level in levels), "api_value")
        return levels


def unique_models(models: list[CatalogModel]) -> list[CatalogModel]:
    require_unique((model.id for model in models), "id")
    return models


ModelCatalog = Annotated[list[CatalogModel], AfterValidator(unique_models)]


class CatalogCredential(OpenAICredential):
    type: Literal["aiw_openai_catalog"] = "aiw_openai_catalog"
    models: ModelCatalog = Field(default_factory=list)

    @classmethod
    def get_chat_model_class(cls) -> type[CatalogResponseModel]:
        return CatalogResponseModel


class ResponseParameters(OpenAIResponseModel.Parameters):
    # Gateways can expose effort strings outside OpenAI's built-in enum.
    reasoning_effort: str | None = None


class CatalogResponseModel(OpenAIResponseModel):
    class Parameters(BaseModel):
        model_config = ConfigDict(extra="forbid")
        level: str | None = None
        max_tokens: TokenCount | None = None
        temperature: float | None = Field(default=None, ge=0, le=2)

    @classmethod
    def list_models(cls, custom_yaml_dir: str | None = None) -> list[ModelCard]:
        # AgentScope applies matching class-level cards after construction.
        # The instance already has the limits from its own credential.
        return []

    def __init__(
        self, credential: CatalogCredential, model: str, parameters: Parameters | None = None
    ) -> None:
        row = next((entry for entry in credential.models if entry.id == model), None)
        if row is None:
            raise ValueError("所选模型已移除，请重新选择")
        selection = parameters or self.Parameters()
        effort = None
        if selection.level is not None:
            mapping = {level.key: level.api_value for level in row.reasoning_levels or []}
            if selection.level not in mapping:
                raise ValueError("思考档位已变更，请重新选择或恢复接口默认")
            effort = mapping[selection.level]
        limits = [n for n in (row.output_size, selection.max_tokens) if n is not None]
        super().__init__(
            credential=credential,
            model=model,
            parameters=ResponseParameters(
                max_tokens=min(limits) if limits else None,
                temperature=selection.temperature,
                reasoning_effort=effort,
            ),
            **({"context_size": row.context_size} if row.context_size is not None else {}),
        )
        self.formatter.input_types = (
            ["text/plain", "image/*"] if row.image_input else ["text/plain"]
        )
