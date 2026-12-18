"""Hypothesis Generator."""

from __future__ import annotations

import uuid
from typing import ClassVar

from pydantic import BaseModel, Field

from ..archive.events import Event, EventKind, make_event
from ..archive.provenance import Actor, ProvenanceBuilder
from ..archive.view import ArchiveView
from ..models.base import CompletionRequest, Message, ModelAdapter, Role
from .base import CapabilityRole


class HypothesisSpec(BaseModel):
    statement: str
    reasoning: str
    supporting_source_ids: list[str] = Field(default_factory=list)
    counterevidence_source_ids: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    falsification_criteria: str
    competing_hypotheses: list[str] = Field(default_factory=list)
    prior_art_check: str
    potential_experiments: list[str] = Field(default_factory=list)
    confidence: float = 0.1


class HypothesisGeneratorOutput(BaseModel):
    hypotheses: list[HypothesisSpec]

    @classmethod
    def null_adapter_response(cls, req: CompletionRequest) -> dict:
        return {"hypotheses": []}


class HypothesisGeneratorRequest(BaseModel):
    research_question: str
    upstream_ledger_ids: list[str] = Field(default_factory=list)


class HypothesisGenerator:
    role: ClassVar[CapabilityRole] = CapabilityRole.HYPOTHESIS_GENERATOR

    def __init__(self, prompt_id: str = "hypothesis_generator.v1", prompt_text: str = "") -> None:
        self._prompt_id = prompt_id
        self._prompt_text = prompt_text

    async def run(self, view: ArchiveView, request: HypothesisGeneratorRequest,
                  adapter: ModelAdapter) -> list[Event]:
        user_msg = (
            f"Research question: {request.research_question}\n\n"
            "Generate at least ONE concrete, falsifiable scientific hypothesis "
            "relevant to this question. For each hypothesis, populate every field "
            "of the schema with real content — especially falsification_criteria, "
            "competing_hypotheses, and prior_art_check. "
            "Do NOT return an empty list. "
            "Leave supporting_source_ids and counterevidence_source_ids as empty arrays [] "
            "(do not invent citations)."
        )
        req = CompletionRequest(
            messages=[
                Message(role=Role.SYSTEM, content=self._prompt_text or "Hypothesis Generator"),
                Message(role=Role.USER, content=user_msg),
            ],
            temperature=0.3,
        )
        out: HypothesisGeneratorOutput = await adapter.complete_structured(req, HypothesisGeneratorOutput)  # type: ignore

        prov = (
            ProvenanceBuilder()
            .model(adapter.descriptor.name, adapter.descriptor.version, adapter.descriptor.provider)
            .prompt(self._prompt_id, self._prompt_text or "Hypothesis Generator")
            .build()
        )

        events: list[Event] = []
        known_sources = set(view.source_identifiers())

        if not out.hypotheses:
            events.append(make_event(
                actor=Actor.CAPABILITY,
                actor_ref=f"hypothesis_generator:{adapter.descriptor.name}",
                kind=EventKind.CHRONICLE_ENTRY,
                subject_id=uuid.uuid4().hex,
                payload={
                    "note": "hypothesis_generator produced zero hypotheses for this question",
                    "question": request.research_question,
                    "reason": "model returned empty list",
                },
                provenance=prov,
            ))
            return events

        for h in out.hypotheses:
            bad = [s for s in (h.supporting_source_ids + h.counterevidence_source_ids)
                   if s not in known_sources]
            if bad:
                events.append(make_event(
                    actor=Actor.CAPABILITY,
                    actor_ref=f"hypothesis_generator:{adapter.descriptor.name}",
                    kind=EventKind.SOURCE_UNVERIFIED_CLAIM,
                    subject_id=uuid.uuid4().hex,
                    payload={"claim": h.statement[:200],
                             "claimed_identifier": bad[0],
                             "context": "hypothesis_generator_attempted_citation"},
                    provenance=prov,
                ))
                continue

            hid = uuid.uuid4().hex
            events.append(make_event(
                actor=Actor.CAPABILITY,
                actor_ref=f"hypothesis_generator:{adapter.descriptor.name}",
                kind=EventKind.HYPOTHESIS_CREATED, subject_id=hid,
                payload=h.model_dump(mode="json"),
                provenance=prov,
            ))
            events.append(make_event(
                actor=Actor.CAPABILITY,
                actor_ref=f"hypothesis_generator:{adapter.descriptor.name}",
                kind=EventKind.LEDGER_ENTRY_CREATED, subject_id=hid,
                payload={"title": h.statement[:120],
                         "research_question_id": None,
                         "description": h.reasoning,
                         "classification": 4,
                         "confidence": h.confidence,
                         "verification_status": "none",
                         "justification": "hypothesis_generator: falsification criteria + competing hypotheses + prior art check present"},
                provenance=prov,
            ))
        return events
