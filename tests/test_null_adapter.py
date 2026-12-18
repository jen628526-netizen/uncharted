import pytest
from pydantic import BaseModel

from uncharted.models.base import CompletionRequest, Message, Role, StructuredOutputError
from uncharted.models.null_adapter import NullAdapter


class Echo(BaseModel):
    value: str

    @classmethod
    def null_adapter_response(cls, req):
        return {"value": "echo"}


class NoHook(BaseModel):
    value: str


def _req(text="hello"):
    return CompletionRequest(messages=[Message(role=Role.USER, content=text)])


async def test_complete_returns_hash_text():
    a = NullAdapter()
    r = await a.complete(_req("hello"))
    assert r.text.startswith("null:")
    assert r.model == "null"


async def test_structured_uses_schema_hook():
    a = NullAdapter()
    out = await a.complete_structured(_req("hi"), Echo)
    assert out.value == "echo"


async def test_structured_refuses_without_hook_or_canned():
    a = NullAdapter()
    with pytest.raises(StructuredOutputError):
        await a.complete_structured(_req("hi"), NoHook)


async def test_canned_overrides_hook():
    a = NullAdapter(canned={NullAdapter._route_key(_req("hi")): {"value": "canned"}})
    out = await a.complete_structured(_req("hi"), Echo)
    assert out.value == "canned"
