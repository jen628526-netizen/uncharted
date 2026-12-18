"""Anomaly Hunter: find things that don't fit."""

from __future__ import annotations

import uuid
from typing import ClassVar, Literal

from pydantic import BaseModel, Field

from ..archive.events import Event, EventKind, make_event
from ..archive.provenance import Actor, ProvenanceBuilder
from ..archive.view import ArchiveView
from ..models.base import CompletionRequest, Message, ModelAdapter, Role
from .base import CapabilityRole

AnomalyLabel = Literal["error", "noise", "resolved_by_literature", "genuine", "unresolved"]


class AnomalySpec(BaseModel):
    description: str
    taxonomy_label: AnomalyLabel
    discrepancy_ref: str
    supporting_source_ids: list[str] = Field(default_factory=list)
    counter_source_ids: list[str] = Field(default_factory=list)


class AnomalyHunterOutput(BaseModel):
    anomalies: list[AnomalySpec]

    @classmethod
    def null_adapter_response(cls, req: CompletionRequest) -> dict:
        return {"anomalies": [{
            "description": "NullAdapter placeholder anomaly.",
            "taxonomy_label": "error", "discrepancy_ref": "null",
            "supporting_source_ids": [], "counter_source_ids": [],
        }]}


class AnomalyHunterRequest(BaseModel):
    research_question: str
    retrieved_source_identifiers: list[str] = Field(default_factory=list)


class AnomalyHunter:
    role: ClassVar[CapabilityRole] = CapabilityRole.ANOMALY_HUNTER

    def __init__(self, prompt_id: str = "anomaly_hunter.v1", prompt_text: str = "") -> None:
        self._prompt_id = prompt_id
        self._prompt_text = prompt_text

    async def run(self, view: ArchiveView, request: AnomalyHunterRequest,
                  adapter: ModelAdapter) -> list[Event]:
        req = CompletionRequest(
            messages=[
                Message(role=Role.SYSTEM, content=self._prompt_text or "Anomaly Hunter"),
                Message(role=Role.USER, content=(
                    request.research_question
                    + "\n\nIMPORTANT: source ids MUST exist in the system's source index. "
                    "If you have no retrieved sources, leave supporting_source_ids as []. "
                    "Do NOT invent citations, author-year references, or PMIDs."
                )),
            ],
            temperature=0.0,
        )
        out: AnomalyHunterOutput = await adapter.complete_structured(req, AnomalyHunterOutput)  # type: ignore

        prov = (
            ProvenanceBuilder()
            .model(adapter.descriptor.name, adapter.descriptor.version, adapter.descriptor.provider)
            .prompt(self._prompt_id, self._prompt_text or "Anomaly Hunter")
            .build()
        )

        events: list[Event] = []
        known_sources = set(view.source_identifiers())

        for a in out.anomalies:
            bad = [s for s in (a.supporting_source_ids + a.counter_source_ids)
                   if s not in known_sources]
            if bad:
                events.append(make_event(
                    actor=Actor.CAPABILITY,
                    actor_ref=f"anomaly_hunter:{adapter.descriptor.name}",
                    kind=EventKind.SOURCE_UNVERIFIED_CLAIM,
                    subject_id=uuid.uuid4().hex,
                    payload={"claim": a.description,
                             "claimed_identifier": bad[0],
                             "context": "anomaly_hunter_attempted_citation"},
                    provenance=prov,
                ))
                continue

            aid = uuid.uuid4().hex
            events.append(make_event(
                actor=Actor.CAPABILITY,
                actor_ref=f"anomaly_hunter:{adapter.descriptor.name}",
                kind=EventKind.ANOMALY_IDENTIFIED, subject_id=aid,
                payload={"description": a.description,
                         "taxonomy_label": a.taxonomy_label,
                         "discrepancy_ref": a.discrepancy_ref,
                         "supporting_source_ids": a.supporting_source_ids,
                         "counter_source_ids": a.counter_source_ids},
                provenance=prov,
            ))
            events.append(make_event(
                actor=Actor.CAPABILITY,
                actor_ref=f"anomaly_hunter:{adapter.descriptor.name}",
                kind=EventKind.LEDGER_ENTRY_CREATED, subject_id=aid,
                payload={"title": a.description[:120],
                         "research_question_id": None,
                         "description": a.description,
                         "classification": 3,
                         "confidence": 0.1 if a.taxonomy_label in ("genuine", "unresolved") else 0.0,
                         "verification_status": "none",
                         "justification": f"anomaly_hunter taxonomy={a.taxonomy_label}"},
                provenance=prov,
            ))
        return events
