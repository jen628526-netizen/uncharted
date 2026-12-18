"""Source Service: retrieve, hash, store, cite."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select

from ..archive.events import Event, EventKind, make_event
from ..archive.provenance import Actor, Provenance, ProvenanceBuilder, sha256_bytes, utcnow
from ..archive.store import SourceRow, Store


class SourceServiceError(Exception):
    pass


class SourceUnavailable(SourceServiceError):
    pass


class SourceService:
    def __init__(self, store: Store, log) -> None:
        self._store = store
        self._log = log

    def retrieve_local_file(
        self, *, identifier: str, path: Path,
        title: str | None = None, authors: list[str] | None = None,
        year: int | None = None, actor_ref: str = "system:source_service",
    ) -> Event:
        if not path.exists():
            return self._mark_unavailable(identifier=identifier,
                reason=f"local file not found: {path}", actor_ref=actor_ref)
        try:
            data = path.read_bytes()
        except OSError as exc:
            return self._mark_unavailable(identifier=identifier,
                reason=f"read failed: {exc}", actor_ref=actor_ref)

        content_hash = sha256_bytes(data)
        source_id = uuid.uuid4().hex
        prov = ProvenanceBuilder().note(f"local_file retrieval from {path}").source(content_hash).build()

        event = make_event(
            actor=Actor.SOURCE_SERVICE, actor_ref=actor_ref,
            kind=EventKind.SOURCE_RETRIEVED, subject_id=source_id,
            payload={
                "kind": "local_file", "identifier": identifier,
                "title": title or path.name, "authors": authors or [],
                "year": year, "retrieved_at": utcnow().isoformat(),
                "content_hash": content_hash, "retrieval_method": "local_file",
                "local_path": str(path),
            },
            provenance=prov,
        )
        self._append_and_project(event)
        return event

    def retrieve_arxiv(self, *, identifier: str, **_: Any) -> Event:
        return self._mark_unavailable(identifier=identifier,
            reason="network retrieval not enabled", actor_ref="system:source_service")

    def retrieve_crossref(self, *, identifier: str, **_: Any) -> Event:
        return self._mark_unavailable(identifier=identifier,
            reason="network retrieval not enabled", actor_ref="system:source_service")

    def is_citable(self, identifier: str) -> bool:
        with self._store.session() as s:
            stmt = select(SourceRow).where(SourceRow.identifier == identifier)
            return s.scalars(stmt).first() is not None

    def resolve(self, identifier: str) -> SourceRow | None:
        with self._store.session() as s:
            stmt = select(SourceRow).where(SourceRow.identifier == identifier)
            return s.scalars(stmt).first()

    def record_unverified_claim(
        self, *, claim: str, claimed_identifier: str,
        actor: Actor, actor_ref: str, provenance: Provenance | None = None,
    ) -> Event:
        event = make_event(
            actor=actor, actor_ref=actor_ref,
            kind=EventKind.SOURCE_UNVERIFIED_CLAIM,
            subject_id=uuid.uuid4().hex,
            payload={"claim": claim, "claimed_identifier": claimed_identifier},
            provenance=provenance or Provenance(),
            confidence_effect="none",
        )
        self._append_and_project(event)
        return event

    def _mark_unavailable(self, *, identifier: str, reason: str, actor_ref: str) -> Event:
        event = make_event(
            actor=Actor.SOURCE_SERVICE, actor_ref=actor_ref,
            kind=EventKind.SOURCE_UNAVAILABLE,
            subject_id=uuid.uuid4().hex,
            payload={"identifier": identifier, "reason": reason},
            provenance=ProvenanceBuilder().note(reason).build(),
        )
        self._append_and_project(event)
        return event

    def _append_and_project(self, event: Event) -> None:
        from ..archive.projections import apply_event
        self._log.append(event)
        with self._store.session() as s:
            apply_event(s, event)
