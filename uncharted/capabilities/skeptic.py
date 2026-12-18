"""Skeptic: the most important capability."""

from __future__ import annotations

from typing import ClassVar

from pydantic import BaseModel, Field

from ..archive.events import Event, EventKind, make_event
from ..archive.provenance import Actor, ProvenanceBuilder
from ..archive.view import ArchiveView
from ..models.base import CompletionRequest, Message, ModelAdapter, Role
from .base import CapabilityRole


class SkepticReview(BaseModel):
    skeptic_passed: bool
    objections: list[str] = Field(default_factory=list)
    fatal_reasons: list[str] = Field(default_factory=list)

    @classmethod
    def null_adapter_response(cls, req: CompletionRequest) -> dict:
        return {"skeptic_passed": False,
                "objections": ["NullAdapter cannot evaluate; treat as unverified."],
                "fatal_reasons": ["skeptic not a real model"]}


class SkepticRequest(BaseModel):
    hypothesis_id: str
    hypothesis_statement: str
    hypothesis_payload: dict


class Skeptic:
    role: ClassVar[CapabilityRole] = CapabilityRole.SKEPTIC

    def __init__(self, prompt_id: str = "skeptic.v1", prompt_text: str = "") -> None:
        self._prompt_id = prompt_id
        self._prompt_text = prompt_text

    async def run(self, view: ArchiveView, request: SkepticRequest,
                  adapter: ModelAdapter) -> list[Event]:
        req = CompletionRequest(
            messages=[
                Message(role=Role.SYSTEM, content=self._prompt_text or "Skeptic"),
                Message(role=Role.USER,
                        content=f"HYPOTHESIS: {request.hypothesis_statement}\n\nPAYLOAD: {request.hypothesis_payload}"),
            ],
            temperature=0.0,
        )
        review: SkepticReview = await adapter.complete_structured(req, SkepticReview)  # type: ignore

        prov = (
            ProvenanceBuilder()
            .model(adapter.descriptor.name, adapter.descriptor.version, adapter.descriptor.provider)
            .prompt(self._prompt_id, self._prompt_text or "Skeptic")
            .note("skeptic review; immutable once recorded")
            .build()
        )

        event = make_event(
            actor=Actor.CAPABILITY,
            actor_ref=f"skeptic:{adapter.descriptor.name}",
            kind=EventKind.CHRONICLE_ENTRY,
            subject_id=request.hypothesis_id,
            payload={"skeptic_passed": review.skeptic_passed,
                     "objections": review.objections,
                     "fatal_reasons": review.fatal_reasons,
                     "for_hypothesis": request.hypothesis_id},
            provenance=prov,
            confidence_effect="none" if review.skeptic_passed else "lower",
        )
        return [event]
