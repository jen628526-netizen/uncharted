"""Projections: derive queryable state from the event log."""

from __future__ import annotations

from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from .events import Event, EventKind
from .store import (
    AssertionEvidenceRow, AssertionRow, ConceptRow, EventRow,
    LedgerEntryRow, LedgerHistoryRow, SourceRow,
)


class MissingDependency(Exception):
    def __init__(self, event_id: str, dep_kind: str, dep_id: str) -> None:
        super().__init__(
            f"Event {event_id} requires {dep_kind} {dep_id!r} which does not exist yet"
        )
        self.event_id = event_id
        self.dep_kind = dep_kind
        self.dep_id = dep_id


class ReplayError(Exception):
    pass


def _as_event_row(e: Event) -> EventRow:
    return EventRow(
        event_id=e.event_id,
        ts=e.ts.isoformat(),
        actor=e.actor.value,
        actor_ref=e.actor_ref,
        kind=e.kind.value,
        subject_id=e.subject_id,
        payload=e.payload,
        prev_event_id=e.prev_event_id,
        provenance=e.provenance.model_dump(mode="json"),
        confidence_effect=e.confidence_effect.value,
    )


def apply_event(session: Session, e: Event) -> None:
    if session.get(EventRow, e.event_id) is not None:
        return

    session.add(_as_event_row(e)); session.flush()

    if e.kind == EventKind.CONCEPT_CREATED:
        session.add(ConceptRow(
            id=e.subject_id,
            name=e.payload["name"],
            aliases=e.payload.get("aliases") or [],
            domain=e.payload.get("domain"),
            definition=e.payload.get("definition"),
            first_event_id=e.event_id,
        ))

    elif e.kind == EventKind.SOURCE_RETRIEVED:
        session.add(SourceRow(
            id=e.subject_id,
            kind=e.payload["kind"],
            identifier=e.payload["identifier"],
            title=e.payload.get("title"),
            authors=e.payload.get("authors") or [],
            year=e.payload.get("year"),
            retrieved_at=e.payload["retrieved_at"],
            content_hash=e.payload["content_hash"],
            retrieval_method=e.payload["retrieval_method"],
            local_path=e.payload.get("local_path"),
        ))

    elif e.kind == EventKind.LEDGER_ENTRY_CREATED:
        session.add(LedgerEntryRow(
            id=e.subject_id,
            title=e.payload["title"],
            research_question_id=e.payload.get("research_question_id"),
            description=e.payload.get("description"),
            classification=e.payload.get("classification", 1),
            confidence=e.payload.get("confidence", 0.0),
            verification_status=e.payload.get("verification_status", "none"),
            created_event=e.event_id,
            last_event=e.event_id,
        ))
        session.add(LedgerHistoryRow(
            ledger_id=e.subject_id,
            classification=e.payload.get("classification", 1),
            event_id=e.event_id,
            justification=e.payload.get("justification"),
        ))

    elif e.kind == EventKind.LEDGER_CLASSIFICATION_CHANGED:
        row = session.get(LedgerEntryRow, e.subject_id)
        if row is None:
            raise MissingDependency(e.event_id, "ledger_entry", e.subject_id)
        row.classification = e.payload["to_class"]
        row.last_event = e.event_id
        if "confidence" in e.payload:
            row.confidence = e.payload["confidence"]
        if "verification_status" in e.payload:
            row.verification_status = e.payload["verification_status"]
        session.add(LedgerHistoryRow(
            ledger_id=e.subject_id,
            classification=e.payload["to_class"],
            event_id=e.event_id,
            justification=e.payload.get("justification"),
        ))

    elif e.kind == EventKind.ASSERTION_CREATED:
        session.add(AssertionRow(
            id=e.subject_id,
            subject_concept=e.payload["subject_concept"],
            predicate=e.payload["predicate"],
            object_ref=e.payload["object_ref"],
            status=e.payload["status"],
            confidence=e.payload["confidence"],
            confidence_method=e.payload.get("confidence_method"),
            created_event=e.event_id,
            last_event=e.event_id,
        ))
        for ev in e.payload.get("supporting_evidence_ids", []) or []:
            session.add(AssertionEvidenceRow(assertion_id=e.subject_id, evidence_id=ev, polarity="supports"))
        for ev in e.payload.get("counterevidence_ids", []) or []:
            session.add(AssertionEvidenceRow(assertion_id=e.subject_id, evidence_id=ev, polarity="contradicts"))

    elif e.kind == EventKind.ASSERTION_STATUS_CHANGED:
        row = session.get(AssertionRow, e.subject_id)
        if row is None:
            raise MissingDependency(e.event_id, "assertion", e.subject_id)
        row.status = e.payload["status"]
        row.last_event = e.event_id
        if "confidence" in e.payload:
            row.confidence = e.payload["confidence"]


def rebuild(events: Iterable[Event], session: Session) -> int:
    n = 0
    for e in events:
        apply_event(session, e)
        n += 1
    session.commit()
    return n


def rebuild_robust(session: Session, events: Iterable[Event]) -> int:
    pending = list(events)
    applied = 0
    while pending:
        still_pending: list[Event] = []
        progress = False
        for e in pending:
            try:
                apply_event(session, e)
                session.commit()
                applied += 1
                progress = True
            except MissingDependency:
                session.rollback()
                still_pending.append(e)
        if not progress and still_pending:
            raise ReplayError(
                f"Unresolvable dependencies for events: {[e.event_id for e in still_pending]}"
            )
        pending = still_pending
    return applied


def get_ledger_history(session: Session, ledger_id: str) -> list[LedgerHistoryRow]:
    stmt = (
        select(LedgerHistoryRow)
        .where(LedgerHistoryRow.ledger_id == ledger_id)
        .order_by(LedgerHistoryRow.id)
    )
    return list(session.scalars(stmt))


def get_source_by_identifier(session: Session, identifier: str) -> SourceRow | None:
    return session.scalars(select(SourceRow).where(SourceRow.identifier == identifier)).first()
