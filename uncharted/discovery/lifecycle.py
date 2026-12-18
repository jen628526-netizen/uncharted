"""Lifecycle orchestrator: the only component that appends events."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..archive.events import Event, EventKind, EventLog, make_event
from ..archive.provenance import Actor, ProvenanceBuilder
from ..archive.store import Store
from ..archive.view import ArchiveView
from ..capabilities.anomaly_hunter import AnomalyHunter, AnomalyHunterRequest
from ..capabilities.cartographer import Cartographer, CartographerRequest
from ..capabilities.connection_engine import ConnectionEngine, ConnectionEngineRequest
from ..capabilities.hypothesis_generator import (
    HypothesisGenerator, HypothesisGeneratorRequest,
)
from ..capabilities.investigator import Investigator, InvestigatorRequest
from ..capabilities.skeptic import Skeptic, SkepticRequest
from ..models.registry import AdapterRegistry


@dataclass
class CycleReport:
    question: str
    events: list[Event] = field(default_factory=list)
    stages_run: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


class Lifecycle:
    def __init__(self, store: Store, log: EventLog, registry: AdapterRegistry) -> None:
        self._store = store
        self._log = log
        self._registry = registry
        from ..sources.service import SourceService
        self._source_service = SourceService(store, log)

    async def run_cycle(self, *, research_question: str,
                        adapter_overrides: dict[str, str] | None = None) -> CycleReport:
        report = CycleReport(question=research_question)

        def _adapter(role: str):
            if adapter_overrides and role in adapter_overrides:
                return self._registry.for_role(adapter_overrides[role])
            return self._registry.for_role(role)

        cartographer = Cartographer(prompt_id="cartographer.v1")
        cart_events = await cartographer.run(
            self._view(), CartographerRequest(research_question=research_question),
            _adapter("cartographer"))
        self._append_all(cart_events)
        report.events.extend(cart_events)
        report.stages_run.append("cartographer")

        report.notes.append("Source retrieval not invoked: local fixtures required.")

        # Seed real sources from PubMed for this question (auto)
        src_events = self._source_service.search_pubmed(query=research_question, max_results=5)
        self._append_all(src_events)
        report.events.extend(src_events)
        report.stages_run.append("source_retrieval")

        ah = AnomalyHunter(prompt_id="anomaly_hunter.v1")
        ah_events = await ah.run(
            self._view(),
            AnomalyHunterRequest(research_question=research_question, retrieved_source_identifiers=[]),
            _adapter("anomaly_hunter"))
        self._append_all(ah_events)
        report.events.extend(ah_events)
        report.stages_run.append("anomaly_hunter")

        ce = ConnectionEngine(prompt_id="connection_engine.v1")
        ce_events = await ce.run(
            self._view(), ConnectionEngineRequest(research_question=research_question),
            _adapter("connection_engine"))
        self._append_all(ce_events)
        report.events.extend(ce_events)
        report.stages_run.append("connection_engine")

        hg = HypothesisGenerator(prompt_id="hypothesis_generator.v1")
        hg_events = await hg.run(
            self._view(), HypothesisGeneratorRequest(research_question=research_question),
            _adapter("hypothesis_generator"))
        self._append_all(hg_events)
        report.events.extend(hg_events)
        report.stages_run.append("hypothesis_generator")

        hyp_events = [e for e in hg_events if e.kind == EventKind.HYPOTHESIS_CREATED]
        skeptic = Skeptic(prompt_id="skeptic.v1")
        for he in hyp_events:
            sk_events = await skeptic.run(
                self._view(),
                SkepticRequest(
                    hypothesis_id=he.subject_id,
                    hypothesis_statement=he.payload.get("statement", ""),
                    hypothesis_payload=he.payload),
                _adapter("skeptic"))
            self._append_all(sk_events)
            report.events.extend(sk_events)
        report.stages_run.append("skeptic")

        inv = Investigator(prompt_id="investigator.v1")
        for he in hyp_events:
            inv_events = await inv.run(
                self._view(),
                InvestigatorRequest(
                    hypothesis_id=he.subject_id,
                    hypothesis_statement=he.payload.get("statement", "")),
                _adapter("investigator"))
            self._append_all(inv_events)
            report.events.extend(inv_events)
        report.stages_run.append("investigator")

        prov = ProvenanceBuilder().note("cycle complete").build()
        self._append_all([make_event(
            actor=Actor.SYSTEM, actor_ref="lifecycle",
            kind=EventKind.SESSION_HANDED_OFF, subject_id="cycle",
            payload={"question": research_question,
                     "stages_run": report.stages_run,
                     "event_count": len(report.events)},
            provenance=prov,
        )])
        return report

    def _view(self) -> ArchiveView:
        with self._store.session() as s:
            return ArchiveView.from_session(s)

    def _append_all(self, events: list[Event]) -> None:
        from ..archive.projections import apply_event
        if not events:
            return
        for e in events:
            self._log.append(e)
        with self._store.session() as s:
            for e in events:
                apply_event(s, e)
