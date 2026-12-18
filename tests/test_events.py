from pathlib import Path

import pytest

from uncharted.archive.events import EventKind, EventLog, make_event
from uncharted.archive.projections import apply_event, rebuild
from uncharted.archive.provenance import Actor, ProvenanceBuilder
from uncharted.archive.store import Store


@pytest.fixture()
def tmp_store(tmp_path: Path):
    store = Store(tmp_path / "test.db")
    store.create_all()
    yield store
    store.drop_all()


@pytest.fixture()
def tmp_log(tmp_path: Path):
    return EventLog(tmp_path / "events.jsonl")


def test_event_round_trip_jsonl(tmp_log):
    e = make_event(actor=Actor.CAPABILITY, actor_ref="cartographer:null",
        kind=EventKind.CONCEPT_CREATED, subject_id="c1",
        payload={"name": "test"},
        provenance=ProvenanceBuilder().note("hi").build())
    tmp_log.append(e)
    events = tmp_log.read_all()
    assert len(events) == 1
    assert events[0].event_id == e.event_id
    assert events[0].kind == EventKind.CONCEPT_CREATED
    assert events[0].provenance.notes == "hi"


def test_concept_projection(tmp_log, tmp_store):
    e = make_event(actor=Actor.CAPABILITY, actor_ref="cartographer",
        kind=EventKind.CONCEPT_CREATED, subject_id="c1",
        payload={"name": "circadian rhythm", "aliases": ["CR"], "domain": "chronobiology"})
    tmp_log.append(e)
    with tmp_store.session() as s:
        apply_event(s, e)
        from uncharted.archive.store import ConceptRow
        row = s.get(ConceptRow, "c1")
        assert row is not None
        assert row.name == "circadian rhythm"
        assert row.aliases == ["CR"]


def test_apply_event_is_idempotent(tmp_log, tmp_store):
    e = make_event(actor=Actor.CAPABILITY, actor_ref="cartographer",
        kind=EventKind.CONCEPT_CREATED, subject_id="c1", payload={"name": "x"})
    with tmp_store.session() as s:
        apply_event(s, e)
        apply_event(s, e)
        from sqlalchemy import select
        from uncharted.archive.store import ConceptRow
        rows = list(s.scalars(select(ConceptRow)))
        assert len(rows) == 1


def test_rebuild_projection_from_log(tmp_log, tmp_store):
    events = [
        make_event(actor=Actor.CAPABILITY, actor_ref="cartographer",
            kind=EventKind.CONCEPT_CREATED, subject_id=f"c{i}",
            payload={"name": f"concept-{i}"})
        for i in range(3)
    ]
    for e in events:
        tmp_log.append(e)
    fresh = Store(tmp_log.path.parent / "rebuilt.db")
    fresh.create_all()
    with fresh.session() as s:
        n = rebuild(tmp_log.read_all(), s)
        from sqlalchemy import select
        from uncharted.archive.store import ConceptRow
        rows = list(s.scalars(select(ConceptRow)))
        assert n == 3
        assert {r.name for r in rows} == {"concept-0", "concept-1", "concept-2"}


def test_ledger_classification_history(tmp_log, tmp_store):
    create = make_event(actor=Actor.CAPABILITY, actor_ref="hypothesis_generator",
        kind=EventKind.LEDGER_ENTRY_CREATED, subject_id="L1",
        payload={"title": "Test", "classification": 1, "confidence": 0.1})
    promote = make_event(actor=Actor.HUMAN, actor_ref="human:reviewer",
        kind=EventKind.LEDGER_CLASSIFICATION_CHANGED, subject_id="L1",
        payload={"from_class": 1, "to_class": 2,
                 "justification": "mechanism sketch added", "confidence": 0.3})
    with tmp_store.session() as s:
        apply_event(s, create)
        apply_event(s, promote)
        from uncharted.archive.projections import get_ledger_history
        from uncharted.archive.store import LedgerEntryRow
        row = s.get(LedgerEntryRow, "L1")
        assert row.classification == 2
        assert row.confidence == 0.3
        history = get_ledger_history(s, "L1")
        assert [h.classification for h in history] == [1, 2]
        assert history[1].justification == "mechanism sketch added"
