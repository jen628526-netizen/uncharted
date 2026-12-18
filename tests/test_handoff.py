from pathlib import Path

import pytest

from uncharted.archive.events import EventLog
from uncharted.archive.handoff import build_resume_packet
from uncharted.archive.store import Store
from uncharted.cli import build_default_registry
from uncharted.discovery.lifecycle import Lifecycle
from tests.test_lifecycle import _registry_with_canned_hypothesis


@pytest.fixture()
def env(tmp_path: Path):
    store = Store(tmp_path / "t.db")
    store.create_all()
    log = EventLog(tmp_path / "events.jsonl")
    yield store, log
    store.drop_all()


async def test_resume_packet_reflects_cycle(env):
    store, log = env
    lifecycle = Lifecycle(store, log, build_default_registry())
    await lifecycle.run_cycle(research_question="circadian rhythm and metabolism")
    packet = build_resume_packet(store)
    assert len(packet.concepts) > 0
    assert len(packet.open_ledger_entries) > 0
    md = packet.to_markdown()
    assert "# Resume Packet" in md
    assert "Concepts in Archive" in md


def test_resume_packet_on_empty_archive(env):
    store, _ = env
    packet = build_resume_packet(store)
    assert packet.concepts == []
    assert packet.open_ledger_entries == []
    assert "# Resume Packet" in packet.to_markdown()


async def test_resume_packet_with_hypothesis_and_skeptic_review(env):
    store, log = env
    lifecycle = Lifecycle(store, log, _registry_with_canned_hypothesis())
    await lifecycle.run_cycle(research_question="test question")
    packet = build_resume_packet(store)
    assert len(packet.hypotheses_with_skeptic) >= 1
    h = packet.hypotheses_with_skeptic[0]
    assert h["skeptic_passed"] is False
    assert len(h["objections"]) >= 1
    md = packet.to_markdown()
    assert "Hypotheses and Skeptic status" in md
