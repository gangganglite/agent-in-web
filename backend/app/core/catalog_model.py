from __future__ import annotations

from typing import Literal

from agentscope.credential import OpenAICredential
from agentscope.model import ModelCard, OpenAIResponseModel
from pydantic import BaseModel, ConfigDict, Field

from app.credentials.domain.model_catalog import ModelCatalog, TokenCount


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
