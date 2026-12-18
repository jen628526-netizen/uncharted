"""ModelAdapter protocol and internal request/response types."""

from __future__ import annotations

from enum import Enum
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field


class Role(str, Enum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class Message(BaseModel):
    role: Role
    content: str


class CompletionRequest(BaseModel):
    messages: list[Message]
    temperature: float = 0.0
    max_tokens: int | None = None
    stop: list[str] | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class CompletionResponse(BaseModel):
    text: str
    model: str
    model_version: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    finish_reason: str | None = None
    raw: dict[str, Any] | None = None


class ModelDescriptor(BaseModel):
    name: str
    version: str | None = None
    provider: str
    context_window: int
    supports_json: bool = True
    supports_tools: bool = False
    supports_streaming: bool = False
    cost_per_1k_input: float | None = None
    cost_per_1k_output: float | None = None
    notes: str | None = None


class AdapterError(Exception):
    pass


class StructuredOutputError(AdapterError):
    pass


@runtime_checkable
class ModelAdapter(Protocol):
    descriptor: ModelDescriptor
    async def complete(self, req: CompletionRequest) -> CompletionResponse: ...
    async def complete_structured(self, req: CompletionRequest, schema: type[BaseModel]) -> BaseModel: ...
