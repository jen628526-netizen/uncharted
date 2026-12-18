import pytest

from uncharted.discovery.gates import GateViolation, PromotionContext, check_promotion


def _ctx(**overrides):
    base = dict(ledger_id="L1", from_class=0, to_class=1,
        source_ids=["s1"], counterevidence_ids=[],
        skeptic_passed=False, skeptic_objections=[])
    base.update(overrides)
    return PromotionContext(**base)


def test_to_class_1_requires_source():
    check_promotion(_ctx(to_class=1))
    with pytest.raises(GateViolation) as exc:
        check_promotion(_ctx(to_class=1, source_ids=[]))
    assert "at least one source" in exc.value.missing


def test_to_class_2_requires_skeptic_and_connection_artifacts():
    with pytest.raises(GateViolation) as exc:
        check_promotion(_ctx(to_class=2, skeptic_passed=False))
    assert "skeptic_passed" in exc.value.missing
    with pytest.raises(GateViolation) as exc:
        check_promotion(_ctx(to_class=2, skeptic_passed=True))
    assert "mechanism_sketch" in exc.value.missing
    assert "testable_consequence" in exc.value.missing
    check_promotion(_ctx(to_class=2, skeptic_passed=True,
        has_mechanism_sketch=True, has_testable_consequence=True))


def test_to_class_3_rejects_error_and_noise():
    for bad in ("error", "noise", None):
        with pytest.raises(GateViolation):
            check_promotion(_ctx(to_class=3, skeptic_passed=True,
                has_discrepancy_ref=True, anomaly_taxonomy_label=bad))
    check_promotion(_ctx(to_class=3, skeptic_passed=True,
        has_discrepancy_ref=True, anomaly_taxonomy_label="genuine"))


def test_to_class_4_requires_hypothesis_artifacts():
    with pytest.raises(GateViolation) as exc:
        check_promotion(_ctx(to_class=4, skeptic_passed=True))
    assert set(exc.value.missing) >= {"falsification_criteria",
        "competing_hypotheses", "prior_art_check"}


def test_to_class_5_requires_human_signoff():
    with pytest.raises(GateViolation) as exc:
        check_promotion(_ctx(to_class=5, skeptic_passed=True,
            investigation_record_id="inv1", human_signoff=False))
    assert "human_signoff (per project policy G.5)" in exc.value.missing
    check_promotion(_ctx(to_class=5, skeptic_passed=True,
        investigation_record_id="inv1", human_signoff=True))


def test_to_class_6_requires_reproducible_computation():
    with pytest.raises(GateViolation):
        check_promotion(_ctx(to_class=6, skeptic_passed=True, computation_reproducible=True))
    check_promotion(_ctx(to_class=6, skeptic_passed=True,
        computation_reproducible=True, computation_matches_prediction=True))


def test_to_class_7_requires_external_experimental_source():
    with pytest.raises(GateViolation):
        check_promotion(_ctx(to_class=7, skeptic_passed=True))
    check_promotion(_ctx(to_class=7, skeptic_passed=True,
        experimental_result_source_ids=["s_ext"]))


def test_to_class_8_requires_two_independent_sources():
    with pytest.raises(GateViolation):
        check_promotion(_ctx(to_class=8, skeptic_passed=True, independent_source_count=1))
    check_promotion(_ctx(to_class=8, skeptic_passed=True, independent_source_count=2))


def test_cannot_promote_backwards():
    with pytest.raises(GateViolation):
        check_promotion(_ctx(from_class=4, to_class=3, skeptic_passed=True))
