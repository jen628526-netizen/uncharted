"""Read-side view of the Archive."""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from .store import AssertionRow, ConceptRow, LedgerEntryRow, LedgerHistoryRow, SourceRow


@dataclass
class ArchiveView:
    concepts: dict[str, ConceptRow] = field(default_factory=dict)
    assertions: dict[str, AssertionRow] = field(default_factory=dict)
    sources: dict[str, SourceRow] = field(default_factory=dict)
    ledger: dict[str, LedgerEntryRow] = field(default_factory=dict)
    ledger_history: dict[str, list[LedgerHistoryRow]] = field(default_factory=dict)

    @classmethod
    def from_session(cls, session: Session) -> "ArchiveView":
        view = cls()
        for c in session.scalars(select(ConceptRow)):
            view.concepts[c.id] = c
        for a in session.scalars(select(AssertionRow)):
            view.assertions[a.id] = a
        for s in session.scalars(select(SourceRow)):
            view.sources[s.id] = s
        for l in session.scalars(select(LedgerEntryRow)):
            view.ledger[l.id] = l
        for h in session.scalars(select(LedgerHistoryRow)):
            view.ledger_history.setdefault(h.ledger_id, []).append(h)
        return view

    def source_identifiers(self) -> list[str]:
        return [s.identifier for s in self.sources.values()]

    def source_by_identifier(self, identifier: str) -> SourceRow | None:
        for s in self.sources.values():
            if s.identifier == identifier:
                return s
        return None

    def is_citable(self, identifier: str) -> bool:
        return self.source_by_identifier(identifier) is not None
