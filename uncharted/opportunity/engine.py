"""Minimal opportunity scoring."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Opportunity:
    question: str
    significance: float = 0.5
    novelty: float = 0.5
    feasibility: float = 0.5
    cost_estimate: float = 1.0
    status: str = "queued"

    def score(self) -> float:
        return (self.significance * 0.3 + self.novelty * 0.3 + self.feasibility * 0.4) / max(
            self.cost_estimate, 0.1)


def rank(opportunities: list[Opportunity]) -> list[Opportunity]:
    return sorted(opportunities, key=lambda o: o.score(), reverse=True)
