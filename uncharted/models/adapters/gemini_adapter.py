"""Gemini adapter — uses Google's generateContent REST endpoint.

No vendor SDK. Pure httpx/requests so it works in Termux and on Render
without extra dependencies beyond httpx.
"""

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

API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiAdapter:
    def __init__(self, model: str = "gemini-3.5-flash-lite", api_key: str | None = None) -> None:
        self.descriptor = ModelDescriptor(
            name="gemini",
            version=model,
            provider="google",
            context_window=1_000_000,
            supports_json=True,
            supports_tools=False,
            cost_per_1k_input=0.0,
            cost_per_1k_output=0.0,
            notes="Google Gemini free tier",
        )
        self._model = model
        self._api_key = api_key or os.environ.get("GEMINI_API_KEY")
        if not self._api_key:
            raise AdapterError("GEMINI_API_KEY not set")
        self._client = httpx.AsyncClient(timeout=60.0)

    async def complete(self, req: CompletionRequest) -> CompletionResponse:
        import asyncio
        payload = self._build_payload(req)
        url = f"{API_BASE}/{self._model}:generateContent?key={self._api_key}"
        last_exc = None
        for attempt in range(4):
            try:
                r = await self._client.post(url, json=payload)
                if r.status_code in (429, 500, 502, 503, 504):
                    last_exc = f"HTTP {r.status_code}"
                    await asyncio.sleep(2 * (attempt + 1))
                    continue
                r.raise_for_status()
                break
            except httpx.HTTPError as exc:
                last_exc = str(exc)
                await asyncio.sleep(2 * (attempt + 1))
        else:
            raise AdapterError(f"Gemini HTTP error after retries: {last_exc}")
        data = r.json()
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError) as exc:
            raise AdapterError(f"Unexpected Gemini response: {data}") from exc
        usage = data.get("usageMetadata", {})
        return CompletionResponse(
            text=text,
            model=self.descriptor.name,
            model_version=self._model,
            input_tokens=usage.get("promptTokenCount"),
            output_tokens=usage.get("candidatesTokenCount"),
        )

    async def complete_structured(self, req: CompletionRequest, schema: type[BaseModel]) -> BaseModel:
        schema_json = json.dumps(schema.model_json_schema())
        augmented = CompletionRequest(
            messages=list(req.messages),
            temperature=req.temperature,
            max_tokens=req.max_tokens,
            stop=req.stop,
        )
        augmented.messages[-1].content += (
            f"\n\nRespond with ONLY a JSON object matching this schema. "
            f"No prose, no markdown fences:\n{schema_json}"
        )
        augmented.extra["json_mode"] = True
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
            raise StructuredOutputError(f"Gemini did not return valid JSON: {text[:500]}") from exc
        try:
            return schema.model_validate(data)
        except Exception as exc:
            raise StructuredOutputError(f"Gemini JSON failed schema: {exc}") from exc

    def _build_payload(self, req: CompletionRequest) -> dict[str, Any]:
        system_parts = [m.content for m in req.messages if m.role.value == "system"]
        contents = []
        for m in req.messages:
            if m.role.value == "system":
                continue
            contents.append({
                "role": "user" if m.role.value == "user" else "model",
                "parts": [{"text": m.content}],
            })
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": req.temperature,
                "maxOutputTokens": req.max_tokens or 8192,
            },
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        if req.max_tokens:
            payload["generationConfig"]["maxOutputTokens"] = req.max_tokens
        if req.extra.get("json_mode"):
            payload["generationConfig"]["responseMimeType"] = "application/json"
        return payload

    async def aclose(self) -> None:
        await self._client.aclose()
