from pathlib import Path

import pytest

from uncharted.archive.events import EventKind
from uncharted.archive.store import Store
from uncharted.archive.view import ArchiveView
from uncharted.capabilities.anomaly_hunter import AnomalyHunter, AnomalyHunterRequest
from uncharted.capabilities.cartographer import Cartographer, CartographerRequest
from uncharted.capabilities.connection_engine import ConnectionEngine, ConnectionEngineRequest
from uncharted.capabilities.hypothesis_generator import (
    HypothesisGenerator, HypothesisGeneratorRequest,
)
from uncharted.models.null_adapter import NullAdapter


@pytest.fixture()
def store(tmp_path: Path):
    s = Store(tmp_path / "t.db")
    s.create_all()
    yield s
    s.drop_all()


@pytest.fixture()
def view(store):
    with store.session() as sess:
        return ArchiveView.from_session(sess)


async def test_cartographer_emits_concepts_and_relationships(view):
    c = Cartographer()
    events = await c.run(view,
        CartographerRequest(research_question="circadian rhythm affects metabolism strongly"),
        NullAdapter())
    kinds = {e.kind for e in events}
    assert EventKind.CONCEPT_CREATED in kinds
    assert EventKind.RELATIONSHIP_CREATED in kinds
    assert all(e.actor.value == "capability" for e in events)


async def test_anomaly_hunter_rejects_unretrieved_citations(view):
    class FabricatingAdapter(NullAdapter):
        async def complete_structured(self, req, schema):
            return schema.model_validate({"anomalies": [{
                "description": "Something weird",
                "taxonomy_label": "genuine",
                "discrepancy_ref": "paper X",
                "supporting_source_ids": ["doi:10.1000/fake"],
                "counter_source_ids": [],
            }]})

    ah = AnomalyHunter()
    events = await ah.run(view, AnomalyHunterRequest(research_question="q"),
        FabricatingAdapter())
    kinds = [e.kind for e in events]
    assert EventKind.SOURCE_UNVERIFIED_CLAIM in kinds
    assert EventKind.ANOMALY_IDENTIFIED not in kinds


async def test_connection_engine_drops_connection_without_mechanism(view):
    class EmptyMechanismAdapter(NullAdapter):
        async def complete_structured(self, req, schema):
            return schema.model_validate({"connections": [{
                "a_concept": "x", "b_concept": "y",
                "mechanism_sketch": "",
                "testable_consequence": "we would see z",
                "assumptions": [], "supporting_source_ids": [],
            }]})

    ce = ConnectionEngine()
    events = await ce.run(view, ConnectionEngineRequest(research_question="q"),
        EmptyMechanismAdapter())
    kinds = [e.kind for e in events]
    assert EventKind.CONNECTION_CREATED not in kinds
    assert EventKind.CHRONICLE_ENTRY in kinds


async def test_hypothesis_generator_rejects_fabricated_source(view):
    class FabricatingAdapter(NullAdapter):
        async def complete_structured(self, req, schema):
            return schema.model_validate({"hypotheses": [{
                "statement": "H", "reasoning": "R",
                "supporting_source_ids": ["doi:10.1000/fake"],
                "counterevidence_source_ids": [], "assumptions": [],
                "falsification_criteria": "F",
                "competing_hypotheses": ["H2"],
                "prior_art_check": "none",
                "potential_experiments": [], "confidence": 0.5,
            }]})

    hg = HypothesisGenerator()
    events = await hg.run(view, HypothesisGeneratorRequest(research_question="q"),
        FabricatingAdapter())
    kinds = [e.kind for e in events]
    assert EventKind.SOURCE_UNVERIFIED_CLAIM in kinds
    assert EventKind.HYPOTHESIS_CREATED not in kinds
