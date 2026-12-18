"""Cartographer: map the knowledge neighbourhood of a research question."""

from __future__ import annotations

import uuid
from typing import ClassVar

from pydantic import BaseModel, Field

from ..archive.events import Event, EventKind, make_event
from ..archive.provenance import Actor, ProvenanceBuilder
from ..archive.view import ArchiveView
from ..models.base import CompletionRequest, Message, ModelAdapter, Role
from .base import CapabilityRole


class ConceptSpec(BaseModel):
    name: str
    aliases: list[str] = Field(default_factory=list)
    domain: str | None = None
    definition: str | None = None


class RelationshipSpec(BaseModel):
    from_name: str
    to_name: str
    kind: str
    strength: float = 0.5


class CartographerRequest(BaseModel):
    research_question: str
    max_concepts: int = 8


class CartographerOutput(BaseModel):
    concepts: list[ConceptSpec]
    relationships: list[RelationshipSpec]
    unknowns: list[str] = Field(default_factory=list)

    @classmethod
    def null_adapter_response(cls, req: CompletionRequest) -> dict:
        q = ""
        for m in reversed(req.messages):
            if m.role == Role.USER:
                q = m.content
                break
        words = [w.strip(".,?!:;()") for w in q.split() if len(w) > 4][:4]
        if not words:
            words = ["unknown_concept"]
        concepts = [
            {"name": w.lower(), "aliases": [], "domain": "auto",
             "definition": f"auto-derived from question word: {w}"}
            for w in words
        ]
        rels = []
        for a, b in zip(concepts, concepts[1:]):
            rels.append({"from_name": a["name"], "to_name": b["name"],
                         "kind": "co_occurs_with", "strength": 0.1})
        return {"concepts": concepts, "relationships": rels,
                "unknowns": ["NullAdapter produced structural placeholders; not real domain mapping."]}


class Cartographer:
    role: ClassVar[CapabilityRole] = CapabilityRole.CARTOGRAPHER

    def __init__(self, prompt_id: str = "cartographer.v1", prompt_text: str = "") -> None:
        self._prompt_id = prompt_id
        self._prompt_text = prompt_text

    async def run(self, view: ArchiveView, request: CartographerRequest,
                  adapter: ModelAdapter) -> list[Event]:
        req = CompletionRequest(
            messages=[
                Message(role=Role.SYSTEM, content=self._prompt_text or "Cartographer"),
                Message(role=Role.USER, content=request.research_question),
            ],
            temperature=0.0,
        )
        out: CartographerOutput = await adapter.complete_structured(req, CartographerOutput)  # type: ignore

        prov = (
            ProvenanceBuilder()
            .model(adapter.descriptor.name, adapter.descriptor.version, adapter.descriptor.provider)
            .prompt(self._prompt_id, self._prompt_text or "Cartographer")
            .note("cartographer produced structural map")
            .build()
        )

        events: list[Event] = []
        name_to_id: dict[str, str] = {}

        # Build an index of existing concepts by normalized name
        existing_by_name: dict[str, str] = {}
        for cid, row in view.concepts.items():
            existing_by_name[(row.name or "").strip().lower()] = cid

        for c in out.concepts:
            norm = c.name.strip().lower()
            if norm in existing_by_name:
                # Reuse the existing concept; do not emit a duplicate
                name_to_id[norm] = existing_by_name[norm]
                continue
            cid = uuid.uuid4().hex
            name_to_id[norm] = cid
            existing_by_name[norm] = cid
            events.append(make_event(
                actor=Actor.CAPABILITY,
                actor_ref=f"cartographer:{adapter.descriptor.name}",
                kind=EventKind.CONCEPT_CREATED, subject_id=cid,
                payload={"name": c.name, "aliases": c.aliases,
                         "domain": c.domain, "definition": c.definition},
                provenance=prov,
            ))
        for r in out.relationships:
            a = name_to_id.get(r.from_name.lower())
            b = name_to_id.get(r.to_name.lower())
            if not a or not b:
                continue
            events.append(make_event(
                actor=Actor.CAPABILITY,
                actor_ref=f"cartographer:{adapter.descriptor.name}",
                kind=EventKind.RELATIONSHIP_CREATED,
                subject_id=uuid.uuid4().hex,
                payload={"from_concept": a, "to_concept": b,
                         "kind": r.kind, "strength": r.strength},
                provenance=prov,
            ))
        return events
