from pathlib import Path

import pytest

from uncharted.archive.events import EventKind, make_event
from uncharted.archive.projections import (
    MissingDependency, ReplayError, apply_event, rebuild_robust,
)
from uncharted.archive.provenance import Actor
from uncharted.archive.store import LedgerEntryRow, Store


@pytest.fixture()
def store(tmp_path: Path):
    s = Store(tmp_path / "t.db")
    s.create_all()
    yield s
    s.drop_all()


def _ledger_create(ledger_id: str = "L1"):
    return make_event(actor=Actor.CAPABILITY, actor_ref="test",
        kind=EventKind.LEDGER_ENTRY_CREATED, subject_id=ledger_id,
        payload={"title": "T", "classification": 1, "confidence": 0.1})


def _ledger_promote(ledger_id: str = "L1"):
    return make_event(actor=Actor.CAPABILITY, actor_ref="test",
        kind=EventKind.LEDGER_CLASSIFICATION_CHANGED, subject_id=ledger_id,
        payload={"from_class": 1, "to_class": 2, "confidence": 0.2, "justification": "promo"})


def test_out_of_order_promote_before_create_succeeds(store):
    create = _ledger_create("L1")
    promote = _ledger_promote("L1")
    with store.session() as s:
        n = rebuild_robust(s, [promote, create])
        assert n == 2
        row = s.get(LedgerEntryRow, "L1")
        assert row is not None
        assert row.classification == 2


def test_apply_event_raises_missing_dependency(store):
    promote = _ledger_promote("MISSING")
    with store.session() as s:
        with pytest.raises(MissingDependency):
            apply_event(s, promote)


def test_rebuild_robust_raises_on_orphan_event(store):
    promote = _ledger_promote("NEVER_CREATED")
    with store.session() as s:
        with pytest.raises(ReplayError):
            rebuild_robust(s, [promote])


def test_rebuild_robust_is_idempotent(store):
    create = _ledger_create("L1")
    promote = _ledger_promote("L1")
    with store.session() as s:
        rebuild_robust(s, [create, promote])
    with store.session() as s:
        n = rebuild_robust(s, [create, promote])
        assert n == 2
        from sqlalchemy import select
        from uncharted.archive.store import LedgerHistoryRow
        rows = list(s.scalars(select(LedgerHistoryRow)))
        assert len(rows) == 2
