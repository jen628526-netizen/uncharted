"""Hypothesis evaluation rubric."""

from __future__ import annotations

from pydantic import BaseModel, Field


RUBRIC_VERSION = "1.0"


class RubricScores(BaseModel):
    evidential_support: int = Field(ge=0, le=5)
    falsifiability: int = Field(ge=0, le=5)
    prior_art_novelty: int = Field(ge=0, le=5)
    mechanistic_plausibility: int = Field(ge=0, le=5)
    competing_explanation_coverage: int = Field(ge=0, le=5)
    reproducibility_of_proposed_test: int = Field(ge=0, le=5)

    def composite(self) -> float:
        vals = list(self.model_dump().values())
        return sum(vals) / len(vals)


PROMOTION_THRESHOLD = 3.0


def passes_promotion(scores: RubricScores) -> bool:
    return scores.composite() >= PROMOTION_THRESHOLD
