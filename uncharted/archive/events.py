"""Append-only event log. The single source of truth."""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Iterator

from pydantic import BaseModel, Field

from .provenance import Actor, Provenance, canonical_json, utcnow


class EventKind(str, Enum):
    CONCEPT_CREATED = "concept.created"
    ASSERTION_CREATED = "assertion.created"
    ASSERTION_STATUS_CHANGED = "assertion.status_changed"
    RELATIONSHIP_CREATED = "relationship.created"
    SOURCE_RETRIEVED = "source.retrieved"
    SOURCE_UNAVAILABLE = "source.unavailable"
    SOURCE_UNVERIFIED_CLAIM = "source.unverified_claim"
    OPPORTUNITY_CREATED = "opportunity.created"
    HYPOTHESIS_CREATED = "hypothesis.created"
    HYPOTHESIS_STATUS_CHANGED = "hypothesis.status_changed"
    CONNECTION_CREATED = "connection.created"
    ANOMALY_IDENTIFIED = "anomaly.identified"
    INVESTIGATION_PLANNED = "investigation.planned"
    INVESTIGATION_BLOCKED = "investigation.blocked"
    INVESTIGATION_RESULT = "investigation.result"
    LEDGER_ENTRY_CREATED = "ledger_entry.created"
    LEDGER_CLASSIFICATION_CHANGED = "ledger_entry.classification_changed"
    SESSION_STARTED = "session.started"
    SESSION_HANDED_OFF = "session.handed_off"
    CHRONICLE_ENTRY = "chronicle.entry"


class ConfidenceEffect(str, Enum):
    RAISE = "raise"
    LOWER = "lower"
    NONE = "none"


class Event(BaseModel):
    event_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    ts: datetime = Field(default_factory=utcnow)
    actor: Actor
    actor_ref: str
    kind: EventKind
    subject_id: str
    payload: dict[str, Any] = Field(default_factory=dict)
    prev_event_id: str | None = None
    provenance: Provenance = Field(default_factory=Provenance)
    confidence_effect: ConfidenceEffect = ConfidenceEffect.NONE

    def to_jsonl(self) -> str:
        return canonical_json(self.model_dump(mode="json"))

    @classmethod
    def from_jsonl(cls, line: str) -> "Event":
        return cls.model_validate_json(line)


class EventLog:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.touch(exist_ok=True)

    @property
    def path(self) -> Path:
        return self._path

    def append(self, event: Event) -> Event:
        with self._path.open("a", encoding="utf-8") as f:
            f.write(event.to_jsonl() + "\n")
        return event

    def iter_events(self) -> Iterator[Event]:
        with self._path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                yield Event.from_jsonl(line)

    def read_all(self) -> list[Event]:
        return list(self.iter_events())

    def count(self) -> int:
        return sum(1 for _ in self.iter_events())


def make_event(
    *,
    actor: Actor,
    actor_ref: str,
    kind: EventKind,
    subject_id: str,
    payload: dict[str, Any] | None = None,
    provenance: Provenance | None = None,
    prev_event_id: str | None = None,
    confidence_effect: ConfidenceEffect = ConfidenceEffect.NONE,
) -> Event:
    return Event(
        actor=actor,
        actor_ref=actor_ref,
        kind=kind,
        subject_id=subject_id,
        payload=payload or {},
        provenance=provenance or Provenance(),
        prev_event_id=prev_event_id,
        confidence_effect=confidence_effect,
    )
