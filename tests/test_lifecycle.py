from pathlib import Path

import pytest

from uncharted.archive.events import EventKind, EventLog
from uncharted.archive.store import Store
from uncharted.capabilities.hypothesis_generator import HypothesisGeneratorOutput
from uncharted.cli import build_default_registry
from uncharted.discovery.lifecycle import Lifecycle
from uncharted.models.null_adapter import NullAdapter
from uncharted.models.registry import AdapterRegistry


@pytest.fixture()
def env(tmp_path: Path):
    store = Store(tmp_path / "t.db")
    store.create_all()
    log = EventLog(tmp_path / "events.jsonl")
    yield store, log
    store.drop_all()


async def test_cycle_produces_events_and_handoff(env):
    store, log = env
    lifecycle = Lifecycle(store, log, build_default_registry())
    report = await lifecycle.run_cycle(research_question="does X affect Y?")
    assert report.stages_run == ["cartographer", "anomaly_hunter",
        "connection_engine", "hypothesis_generator", "skeptic", "investigator"]
    kinds = [e.kind for e in report.events]
    assert EventKind.CONCEPT_CREATED in kinds
    assert EventKind.ANOMALY_IDENTIFIED in kinds
    assert EventKind.LEDGER_ENTRY_CREATED in kinds
    assert log.count() >= len(report.events)


async def test_default_registry_skeptic_not_independent(env):
    store, log = env
    registry = build_default_registry()
    assert registry.assert_skeptic_independence("hypothesis_generator", "skeptic") is False


class _CannedHypothesisAdapter(NullAdapter):
    async def complete_structured(self, req, schema):
        if schema is HypothesisGeneratorOutput:
            return schema.model_validate({"hypotheses": [{
                "statement": "Test hypothesis",
                "reasoning": "Some reasoning",
                "supporting_source_ids": [],
                "counterevidence_source_ids": [],
                "assumptions": [],
                "falsification_criteria": "If X then not Y",
                "competing_hypotheses": ["Alternative explanation"],
                "prior_art_check": "unknown",
                "potential_experiments": ["Proposed experiment"],
                "confidence": 0.2,
            }]})
        return await super().complete_structured(req, schema)


def _registry_with_canned_hypothesis() -> AdapterRegistry:
    reg = AdapterRegistry()
    reg.register_adapter("canned_h", _CannedHypothesisAdapter())
    reg.register_adapter("null", NullAdapter())
    for role in ("cartographer", "anomaly_hunter", "connection_engine", "investigator"):
        reg.bind_role(role, "null")
    reg.bind_role("hypothesis_generator", "canned_h")
    reg.bind_role("skeptic", "null")
    return reg


async def test_cycle_with_canned_hypothesis_exercises_skeptic_and_investigator(env):
    store, log = env
    lifecycle = Lifecycle(store, log, _registry_with_canned_hypothesis())
    report = await lifecycle.run_cycle(research_question="test question")
    kinds = [e.kind for e in report.events]
    assert EventKind.HYPOTHESIS_CREATED in kinds
    assert EventKind.CHRONICLE_ENTRY in kinds
    assert EventKind.INVESTIGATION_PLANNED in kinds
    assert EventKind.INVESTIGATION_BLOCKED in kinds
