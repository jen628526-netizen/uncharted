"""Groq adapter — uses Groq's OpenAI-compatible chat completions API."""

from __future__ import annotations

import json
import os
from typing import Any

import httpx
from pydantic import BaseModel

from ..base import (
    AdapterError,
    CompletionRequest,
    CompletionResponse,
    ModelDescriptor,
    StructuredOutputError,
)

API_URL = "https://api.groq.com/openai/v1/chat/completions"


class GroqAdapter:
    def __init__(self, model: str = "llama-3.3-70b-versatile", api_key: str | None = None) -> None:
        self.descriptor = ModelDescriptor(
            name="groq",
            version=model,
            provider="groq",
            context_window=128_000,
            supports_json=True,
            supports_tools=False,
            cost_per_1k_input=0.0,
            cost_per_1k_output=0.0,
            notes="Groq free tier",
        )
        self._model = model
        self._api_key = api_key or os.environ.get("GROQ_API_KEY")
        if not self._api_key:
            raise AdapterError("GROQ_API_KEY not set")
        self._client = httpx.AsyncClient(timeout=60.0)

    async def complete(self, req: CompletionRequest) -> CompletionResponse:
        import asyncio
        payload = self._build_payload(req, json_mode=False)
        headers = {"Authorization": f"Bearer {self._api_key}"}
        last_exc = None
        for attempt in range(4):
            try:
                r = await self._client.post(API_URL, json=payload, headers=headers)
                if r.status_code in (429, 500, 502, 503, 504):
                    last_exc = f"HTTP {r.status_code}"
                    await asyncio.sleep(2 * (attempt + 1))
                    continue
                r.raise_for_status()
                data = r.json()
                text = data["choices"][0]["message"]["content"]
                usage = data.get("usage", {})
                return CompletionResponse(
                    text=text,
                    model=self.descriptor.name,
                    model_version=self._model,
                    input_tokens=usage.get("prompt_tokens"),
                    output_tokens=usage.get("completion_tokens"),
                )
            except httpx.HTTPError as exc:
                last_exc = str(exc)
                await asyncio.sleep(2 * (attempt + 1))
        raise AdapterError(f"Groq HTTP error after retries: {last_exc}")

    async def complete_structured(self, req: CompletionRequest, schema: type[BaseModel]) -> BaseModel:
        schema_json = json.dumps(schema.model_json_schema())
        augmented = CompletionRequest(
            messages=list(req.messages),
            temperature=req.temperature,
            max_tokens=req.max_tokens,
        )
        augmented.messages[-1].content += (
            f"\n\nRespond with ONLY a JSON object matching this schema. "
            f"No prose, no markdown fences:\n{schema_json}"
        )
        resp = await self.complete(augmented)
        text = resp.text.strip()
        if text.startswith("```"):
            text = text.split("```")[1]
            if text.startswith("json"):
                text = text[4:]
            text = text.strip()
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise StructuredOutputError(f"Groq did not return valid JSON: {text[:500]}") from exc
        try:
            return schema.model_validate(data)
        except Exception as exc:
            raise StructuredOutputError(f"Groq JSON failed schema: {exc}") from exc

    def _build_payload(self, req: CompletionRequest, json_mode: bool) -> dict[str, Any]:
        messages = [{"role": m.role.value, "content": m.content} for m in req.messages]
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": req.temperature,
        }
        if req.max_tokens:
            payload["max_tokens"] = req.max_tokens
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        return payload

    async def aclose(self) -> None:
        await self._client.aclose()
