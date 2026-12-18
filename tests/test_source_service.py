from pathlib import Path

import pytest

from uncharted.archive.events import EventKind, EventLog
from uncharted.archive.provenance import Actor
from uncharted.archive.store import Store
from uncharted.sources.service import SourceService


@pytest.fixture()
def env(tmp_path: Path):
    store = Store(tmp_path / "test.db")
    store.create_all()
    log = EventLog(tmp_path / "events.jsonl")
    svc = SourceService(store, log)
    yield svc, store, log, tmp_path
    store.drop_all()


def test_retrieve_local_file_hashes_and_projects(env):
    svc, store, log, tmp_path = env
    f = tmp_path / "paper.txt"
    f.write_text("abstract: some content")
    event = svc.retrieve_local_file(identifier="local:paper.txt", path=f,
        title="Test Paper", authors=["Alice"], year=2024)
    assert event.kind == EventKind.SOURCE_RETRIEVED
    assert event.provenance.source_hashes
    assert svc.is_citable("local:paper.txt")
    row = svc.resolve("local:paper.txt")
    assert row.title == "Test Paper"
    assert len(row.content_hash) == 64


def test_missing_local_file_becomes_unavailable(env):
    svc, store, log, tmp_path = env
    event = svc.retrieve_local_file(identifier="local:missing.txt",
        path=tmp_path / "does_not_exist.txt")
    assert event.kind == EventKind.SOURCE_UNAVAILABLE
    assert not svc.is_citable("local:missing.txt")


def test_unverified_claim_is_recorded_and_not_citable(env):
    svc, store, log, tmp_path = env
    event = svc.record_unverified_claim(claim="Paper X shows Y",
        claimed_identifier="doi:10.1000/fake", actor=Actor.CAPABILITY,
        actor_ref="hypothesis_generator:null")
    assert event.kind == EventKind.SOURCE_UNVERIFIED_CLAIM
    assert not svc.is_citable("doi:10.1000/fake")


def test_network_adapters_are_stubbed_unavailable(env):
    svc, store, log, tmp_path = env
    e1 = svc.retrieve_arxiv(identifier="arXiv:1234.5678")
    e2 = svc.retrieve_crossref(identifier="doi:10.1000/x")
    assert e1.kind == EventKind.SOURCE_UNAVAILABLE
    assert e2.kind == EventKind.SOURCE_UNAVAILABLE
    assert not svc.is_citable("arXiv:1234.5678")
