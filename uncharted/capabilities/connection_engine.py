"""Connection Engine: relationships between domains."""

from __future__ import annotations

import uuid
from typing import ClassVar

from pydantic import BaseModel, Field

from ..archive.events import Event, EventKind, make_event
from ..archive.provenance import Actor, ProvenanceBuilder
from ..archive.view import ArchiveView
from ..models.base import CompletionRequest, Message, ModelAdapter, Role
from .base import CapabilityRole


class ConnectionSpec(BaseModel):
    a_concept: str
    b_concept: str
    mechanism_sketch: str = ""
    testable_consequence: str = ""
    assumptions: list[str] = Field(default_factory=list)
    supporting_source_ids: list[str] = Field(default_factory=list)


class ConnectionEngineOutput(BaseModel):
    connections: list[ConnectionSpec]

    @classmethod
    def null_adapter_response(cls, req: CompletionRequest) -> dict:
        return {"connections": []}


class ConnectionEngineRequest(BaseModel):
    research_question: str
    concept_ids: list[str] = Field(default_factory=list)


class ConnectionEngine:
    role: ClassVar[CapabilityRole] = CapabilityRole.CONNECTION_ENGINE

    def __init__(self, prompt_id: str = "connection_engine.v1", prompt_text: str = "") -> None:
        self._prompt_id = prompt_id
        self._prompt_text = prompt_text

    async def run(self, view: ArchiveView, request: ConnectionEngineRequest,
                  adapter: ModelAdapter) -> list[Event]:
        req = CompletionRequest(
            messages=[
                Message(role=Role.SYSTEM, content=self._prompt_text or "Connection Engine"),
                Message(role=Role.USER, content=(
                    request.research_question
                    + "\n\nIMPORTANT: source ids MUST exist in the system's source index. "
                    "If you have no retrieved sources, leave supporting_source_ids as []. "
                    "Do NOT invent citations, author-year references, or PMIDs."
                )),
            ],
            temperature=0.0,
        )
        out: ConnectionEngineOutput = await adapter.complete_structured(req, ConnectionEngineOutput)  # type: ignore

        prov = (
            ProvenanceBuilder()
            .model(adapter.descriptor.name, adapter.descriptor.version, adapter.descriptor.provider)
            .prompt(self._prompt_id, self._prompt_text or "Connection Engine")
            .build()
        )

        events: list[Event] = []
        known_sources = set(view.source_identifiers())

        for c in out.connections:
            if not c.mechanism_sketch.strip() or not c.testable_consequence.strip():
                events.append(make_event(
                    actor=Actor.CAPABILITY,
                    actor_ref=f"connection_engine:{adapter.descriptor.name}",
                    kind=EventKind.CHRONICLE_ENTRY,
                    subject_id=uuid.uuid4().hex,
                    payload={"note": "connection rejected: missing mechanism_sketch or testable_consequence",
                             "a": c.a_concept, "b": c.b_concept},
                    provenance=prov,
                ))
                continue

            bad = [s for s in c.supporting_source_ids if s not in known_sources]
            if bad:
                events.append(make_event(
                    actor=Actor.CAPABILITY,
                    actor_ref=f"connection_engine:{adapter.descriptor.name}",
                    kind=EventKind.SOURCE_UNVERIFIED_CLAIM,
                    subject_id=uuid.uuid4().hex,
                    payload={"claim": f"connection {c.a_concept} to {c.b_concept}",
                             "claimed_identifier": bad[0],
                             "context": "connection_engine_attempted_citation"},
                    provenance=prov,
                ))
                continue

            cid = uuid.uuid4().hex
            events.append(make_event(
                actor=Actor.CAPABILITY,
                actor_ref=f"connection_engine:{adapter.descriptor.name}",
                kind=EventKind.CONNECTION_CREATED, subject_id=cid,
                payload={"a_concept": c.a_concept, "b_concept": c.b_concept,
                         "mechanism_sketch": c.mechanism_sketch,
                         "testable_consequence": c.testable_consequence,
                         "assumptions": c.assumptions,
                         "supporting_source_ids": c.supporting_source_ids},
                provenance=prov,
            ))
            events.append(make_event(
                actor=Actor.CAPABILITY,
                actor_ref=f"connection_engine:{adapter.descriptor.name}",
                kind=EventKind.LEDGER_ENTRY_CREATED, subject_id=cid,
                payload={"title": f"Connection: {c.a_concept} to {c.b_concept}",
                         "research_question_id": None,
                         "description": c.mechanism_sketch,
                         "classification": 2,
                         "confidence": 0.2,
                         "verification_status": "none",
                         "justification": "connection_engine: mechanism sketch + testable consequence present"},
                provenance=prov,
            ))
        return events
