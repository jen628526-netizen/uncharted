"""Promotion gates for the Discovery Ledger."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import Any


class DiscoveryClass(IntEnum):
    OBSERVATION = 1
    INTERESTING_CONNECTION = 2
    RESEARCH_ANOMALY = 3
    PRELIMINARY_HYPOTHESIS = 4
    INVESTIGATED_HYPOTHESIS = 5
    COMPUTATIONALLY_SUPPORTED = 6
    EXPERIMENTALLY_SUPPORTED = 7
    INDEPENDENTLY_CORROBORATED = 8


CLASS_NAMES = {
    1: "observation", 2: "interesting_connection", 3: "research_anomaly",
    4: "preliminary_hypothesis", 5: "investigated_hypothesis",
    6: "computationally_supported", 7: "experimentally_supported",
    8: "independently_corroborated",
}


class GateViolation(Exception):
    def __init__(self, from_class: int, to_class: int, missing: list[str]) -> None:
        self.from_class = from_class
        self.to_class = to_class
        self.missing = missing
        super().__init__(
            f"Cannot promote from class {from_class} to {to_class}; missing: {', '.join(missing)}"
        )


@dataclass(frozen=True)
class PromotionContext:
    ledger_id: str
    from_class: int
    to_class: int
    source_ids: list[str]
    counterevidence_ids: list[str]
    skeptic_passed: bool
    skeptic_objections: list[str]
    has_mechanism_sketch: bool = False
    has_testable_consequence: bool = False
    has_discrepancy_ref: bool = False
    anomaly_taxonomy_label: str | None = None
    has_falsification_criteria: bool = False
    has_competing_hypotheses: bool = False
    has_prior_art_check: bool = False
    investigation_record_id: str | None = None
    computation_reproducible: bool = False
    computation_matches_prediction: bool = False
    experimental_result_source_ids: list[str] | None = None
    independent_source_count: int = 0
    human_signoff: bool = False
    extra: dict[str, Any] | None = None


def _require(cond: bool, missing: list[str], label: str) -> None:
    if not cond:
        missing.append(label)


def check_promotion(ctx: PromotionContext) -> None:
    if ctx.to_class <= ctx.from_class:
        raise GateViolation(ctx.from_class, ctx.to_class,
            ["to_class must be strictly greater than from_class"])
    if not (1 <= ctx.to_class <= 8):
        raise GateViolation(ctx.from_class, ctx.to_class, [f"invalid target class {ctx.to_class}"])

    missing: list[str] = []

    if ctx.to_class >= 2:
        _require(ctx.skeptic_passed, missing, "skeptic_passed")
    if ctx.to_class >= 2:
        _require(len(ctx.source_ids) > 0, missing, "at least one source")

    if ctx.to_class == 1:
        _require(len(ctx.source_ids) > 0, missing, "at least one source")
    elif ctx.to_class == 2:
        _require(ctx.has_mechanism_sketch, missing, "mechanism_sketch")
        _require(ctx.has_testable_consequence, missing, "testable_consequence")
    elif ctx.to_class == 3:
        _require(ctx.has_discrepancy_ref, missing, "discrepancy_ref")
        _require(ctx.anomaly_taxonomy_label in ("genuine", "unresolved"), missing,
            "anomaly_taxonomy_label in {genuine, unresolved}")
    elif ctx.to_class == 4:
        _require(ctx.has_falsification_criteria, missing, "falsification_criteria")
        _require(ctx.has_competing_hypotheses, missing, "competing_hypotheses")
        _require(ctx.has_prior_art_check, missing, "prior_art_check")
    elif ctx.to_class == 5:
        _require(ctx.investigation_record_id is not None, missing, "investigation_record_id")
        _require(ctx.human_signoff, missing, "human_signoff (per project policy G.5)")
    elif ctx.to_class == 6:
        _require(ctx.computation_reproducible, missing, "computation_reproducible")
        _require(ctx.computation_matches_prediction, missing, "computation_matches_prediction")
    elif ctx.to_class == 7:
        ext = ctx.experimental_result_source_ids or []
        _require(len(ext) > 0, missing, "experimental_result_source_ids (non-empty)")
    elif ctx.to_class == 8:
        _require(ctx.independent_source_count >= 2, missing, "independent_source_count >= 2")

    if missing:
        raise GateViolation(ctx.from_class, ctx.to_class, missing)
