"""Shared types for capabilities."""

from __future__ import annotations

from enum import Enum
from typing import Protocol, runtime_checkable

from pydantic import BaseModel

from ..archive.events import Event
from ..archive.view import ArchiveView
from ..models.base import ModelAdapter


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
