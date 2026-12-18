"""Provenance: the spine of scientific integrity."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


class Actor(str, Enum):
    CAPABILITY = "capability"
    MODEL_ADAPTER = "model_adapter"
    HUMAN = "human"
    SYSTEM = "system"
    SOURCE_SERVICE = "source_service"


class ToolCall(BaseModel):
    tool: str
    args_hash: str
    result_hash: str | None = None
    at: datetime = Field(default_factory=utcnow)
    error: str | None = None


class Provenance(BaseModel):
    model: str | None = None
    model_version: str | None = None
    adapter: str | None = None
    prompt_id: str | None = None
    prompt_hash: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    source_hashes: list[str] = Field(default_factory=list)
    notes: str | None = None

    def fingerprint(self) -> str:
        return sha256_text(canonical_json(self.model_dump(mode="json")))


class ProvenanceBuilder:
    def __init__(self) -> None:
        self._p: dict[str, Any] = {"tool_calls": [], "source_hashes": []}

    def model(self, name: str, version: str | None = None, adapter: str | None = None) -> "ProvenanceBuilder":
        self._p["model"] = name
        self._p["model_version"] = version
        self._p["adapter"] = adapter
        return self

    def prompt(self, prompt_id: str, prompt_text: str) -> "ProvenanceBuilder":
        self._p["prompt_id"] = prompt_id
        self._p["prompt_hash"] = sha256_text(prompt_text)
        return self

    def tool_call(self, tool: str, args: Any, result: Any = None, error: str | None = None) -> "ProvenanceBuilder":
        self._p["tool_calls"].append(
            ToolCall(
                tool=tool,
                args_hash=sha256_text(canonical_json(args)),
                result_hash=sha256_text(canonical_json(result)) if result is not None else None,
                error=error,
            )
        )
        return self

    def source(self, content_hash: str) -> "ProvenanceBuilder":
        self._p["source_hashes"].append(content_hash)
        return self

    def note(self, text: str) -> "ProvenanceBuilder":
        self._p["notes"] = text
        return self

    def build(self) -> Provenance:
        return Provenance(**self._p)
