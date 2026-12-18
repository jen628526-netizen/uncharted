"""Investigator: turn a hypothesis into a plan, then execute what it can."""

from __future__ import annotations

import uuid
from typing import ClassVar

from pydantic import BaseModel, Field

from ..archive.events import Event, EventKind, make_event
from ..archive.provenance import Actor, ProvenanceBuilder
from ..archive.view import ArchiveView
from ..models.base import CompletionRequest, Message, ModelAdapter, Role
from .base import CapabilityRole


class InvestigationPlan(BaseModel):
    sources_to_retrieve: list[str] = Field(default_factory=list)
    computations_to_run: list[str] = Field(default_factory=list)
    experiments_proposed: list[str] = Field(default_factory=list)
    falsification_test: str
    blocked_reason: str | None = None

    @classmethod
    def null_adapter_response(cls, req: CompletionRequest) -> dict:
        return {"sources_to_retrieve": [], "computations_to_run": [],
                "experiments_proposed": ["placeholder experiment"],
                "falsification_test": "NullAdapter cannot design a real test.",
                "blocked_reason": "NullAdapter has no tools; investigation cannot proceed."}


class InvestigatorRequest(BaseModel):
    hypothesis_id: str
    hypothesis_statement: str


class Investigator:
    role: ClassVar[CapabilityRole] = CapabilityRole.INVESTIGATOR

    def __init__(self, prompt_id: str = "investigator.v1", prompt_text: str = "") -> None:
        self._prompt_id = prompt_id
        self._prompt_text = prompt_text

    async def run(self, view: ArchiveView, request: InvestigatorRequest,
                  adapter: ModelAdapter) -> list[Event]:
        req = CompletionRequest(
            messages=[
                Message(role=Role.SYSTEM, content=self._prompt_text or "Investigator"),
                Message(role=Role.USER, content=request.hypothesis_statement),
            ],
            temperature=0.0,
        )
        plan: InvestigationPlan = await adapter.complete_structured(req, InvestigationPlan)  # type: ignore

        prov = (
            ProvenanceBuilder()
            .model(adapter.descriptor.name, adapter.descriptor.version, adapter.descriptor.provider)
            .prompt(self._prompt_id, self._prompt_text or "Investigator")
            .build()
        )

        events: list[Event] = []
        inv_id = uuid.uuid4().hex
        events.append(make_event(
            actor=Actor.CAPABILITY,
            actor_ref=f"investigator:{adapter.descriptor.name}",
            kind=EventKind.INVESTIGATION_PLANNED, subject_id=inv_id,
            payload={"hypothesis_id": request.hypothesis_id,
                     "plan": plan.model_dump(mode="json"), "performed": False},
            provenance=prov,
        ))
        if plan.blocked_reason:
            events.append(make_event(
                actor=Actor.CAPABILITY,
                actor_ref=f"investigator:{adapter.descriptor.name}",
                kind=EventKind.INVESTIGATION_BLOCKED, subject_id=inv_id,
                payload={"hypothesis_id": request.hypothesis_id,
                         "reason": plan.blocked_reason},
                provenance=prov,
            ))
        return events
