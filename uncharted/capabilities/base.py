"""Shared types for capabilities."""

from __future__ import annotations

from enum import Enum
from typing import Protocol, runtime_checkable

from pydantic import BaseModel

from ..archive.events import Event
from ..archive.view import ArchiveView
from ..models.base import ModelAdapter


def resolve_citations(identifiers: list[str], source_service) -> tuple[list[str], list[str]]:
    """For a list of cited identifiers, return (valid_ids, invalid_ids).

    Valid: sources that exist in Archive, OR arXiv IDs we just fetched.
    Invalid: anything else — will be recorded as unverified claims.
    """
    if source_service is None:
        return [], list(identifiers)
    valid, invalid = [], []
    for ident in identifiers:
        if source_service.is_citable(ident):
            valid.append(ident)
            continue
        fetched = source_service.ensure_retrieved(ident)
        if fetched and source_service.is_citable(ident):
            valid.append(ident)
        else:
            invalid.append(ident)
    return valid, invalid


class CapabilityRole(str, Enum):
    CARTOGRAPHER = "cartographer"
    ANOMALY_HUNTER = "anomaly_hunter"
    CONNECTION_ENGINE = "connection_engine"
    HYPOTHESIS_GENERATOR = "hypothesis_generator"
    SKEPTIC = "skeptic"
    INVESTIGATOR = "investigator"


@runtime_checkable
class Capability(Protocol):
    role: CapabilityRole
    async def run(self, view: ArchiveView, request: BaseModel,
                  adapter: ModelAdapter) -> list[Event]: ...
