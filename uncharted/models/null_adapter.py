"""Deterministic adapter for tests and offline development."""

from __future__ import annotations

import hashlib
from typing import Any

from pydantic import BaseModel

from .base import (
    CompletionRequest, CompletionResponse, ModelDescriptor, StructuredOutputError,
)


class NullAdapter:
    descriptor = ModelDescriptor(
        name="null", version="0.1", provider="uncharted",
        context_window=8192, supports_json=True, supports_tools=False,
        cost_per_1k_input=0.0, cost_per_1k_output=0.0,
        notes="Deterministic offline adapter. Not a model.",
    )

    def __init__(self, canned: dict[str, Any] | None = None) -> None:
        self._canned = canned or {}

    async def complete(self, req: CompletionRequest) -> CompletionResponse:
        key = self._route_key(req)
        text = str(self._canned[key]) if key in self._canned else f"null:{key}"
        return CompletionResponse(text=text, model=self.descriptor.name,
            model_version=self.descriptor.version)

    async def complete_structured(self, req: CompletionRequest, schema: type[BaseModel]) -> BaseModel:
        key = self._route_key(req)
        if key in self._canned:
            payload = self._canned[key]
            try:
                return schema.model_validate(payload)
            except Exception as e:
                raise StructuredOutputError(
                    f"NullAdapter canned payload for {schema.__name__} invalid: {e}") from e
        hook = getattr(schema, "null_adapter_response", None)
        if callable(hook):
            payload = hook(req)
            try:
                return schema.model_validate(payload)
            except Exception as e:
                raise StructuredOutputError(
                    f"NullAdapter hook for {schema.__name__} produced invalid payload: {e}") from e
        raise StructuredOutputError(
            f"NullAdapter has no canned response or schema hook for {schema.__name__}."
        )

    @staticmethod
    def _route_key(req: CompletionRequest) -> str:
        last_user = ""
        for m in reversed(req.messages):
            if m.role.value == "user":
                last_user = m.content
                break
        return hashlib.sha256(last_user.encode("utf-8")).hexdigest()[:16]
