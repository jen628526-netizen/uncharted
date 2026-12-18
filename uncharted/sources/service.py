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
        """Fetch a paper's metadata from arXiv and record it.

        identifier is either 'arXiv:1234.5678' or '1234.5678'.
        Fetches the Atom feed, hashes its title+abstract (stable content),
        and records a SOURCE_RETRIEVED event if found.
        """
        import httpx
        arxiv_id = identifier.split(":")[-1].strip()
        url = f"http://export.arxiv.org/api/query?id_list={arxiv_id}"
        try:
            r = httpx.get(url, timeout=15.0)
            r.raise_for_status()
        except Exception as exc:
            return self._mark_unavailable(
                identifier=identifier,
                reason=f"arxiv fetch failed: {exc}",
                actor_ref="system:source_service",
            )
        xml = r.text
        if "<entry>" not in xml:
            return self._mark_unavailable(
                identifier=identifier,
                reason="arxiv: no entry for id",
                actor_ref="system:source_service",
            )
        # crude extraction - sufficient for hashing and provenance
        import re
        title_m = re.search(r"<title>([^<]+)</title>", xml)
        summary_m = re.search(r"<summary>([^<]+)</summary>", xml)
        published_m = re.search(r"<published>(\d{4})", xml)
        title = title_m.group(1).strip() if title_m else arxiv_id
        summary = summary_m.group(1).strip() if summary_m else ""
        year = int(published_m.group(1)) if published_m else None
        content_hash = sha256_bytes((title + "\n" + summary).encode("utf-8"))

        event = make_event(
            actor=Actor.SOURCE_SERVICE,
            actor_ref="system:source_service",
            kind=EventKind.SOURCE_RETRIEVED,
            subject_id=uuid.uuid4().hex,
            payload={
                "kind": "arxiv",
                "identifier": f"arXiv:{arxiv_id}",
                "title": title,
                "authors": [],
                "year": year,
                "retrieved_at": utcnow().isoformat(),
                "content_hash": content_hash,
                "retrieval_method": "arxiv_api",
                "local_path": None,
            },
            provenance=ProvenanceBuilder().note(f"arxiv atom fetch: {arxiv_id}").source(content_hash).build(),
        )
        self._append_and_project(event)
        return event

    def retrieve_pubmed(self, *, identifier: str, **_: Any) -> Event:
        import httpx, re
        pmid = re.sub(r"^PMID:", "", identifier, flags=re.IGNORECASE).strip()
        if not pmid.isdigit():
            return self._mark_unavailable(
                identifier=identifier,
                reason=f"not a valid PMID: {identifier}",
                actor_ref="system:source_service",
            )
        url = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?db=pubmed&id={pmid}&retmode=json"
        try:
            r = httpx.get(url, timeout=15.0)
            r.raise_for_status()
            data = r.json()
            result = data.get("result", {}).get(pmid, {})
            title = result.get("title", pmid)
            pubdate = result.get("pubdate", "")
            year_m = re.search(r"(\d{4})", pubdate)
            year = int(year_m.group(1)) if year_m else None
            authors_list = [a.get("name", "") for a in result.get("authors", [])]
            content_hash = sha256_bytes((title + "\n" + pubdate).encode("utf-8"))
        except Exception as exc:
            return self._mark_unavailable(
                identifier=identifier,
                reason=f"pubmed fetch failed: {exc}",
                actor_ref="system:source_service",
            )
        event = make_event(
            actor=Actor.SOURCE_SERVICE,
            actor_ref="system:source_service",
            kind=EventKind.SOURCE_RETRIEVED,
            subject_id=uuid.uuid4().hex,
            payload={
                "kind": "pubmed",
                "identifier": f"PMID:{pmid}",
                "title": title,
                "authors": authors_list,
                "year": year,
                "retrieved_at": utcnow().isoformat(),
                "content_hash": content_hash,
                "retrieval_method": "pubmed_esummary",
                "local_path": None,
            },
            provenance=ProvenanceBuilder().note(f"pubmed fetch: {pmid}").source(content_hash).build(),
        )
        self._append_and_project(event)
        return event

    def retrieve_crossref(self, *, identifier: str, **_: Any) -> Event:
        return self._mark_unavailable(identifier=identifier,
            reason="network retrieval not enabled", actor_ref="system:source_service")

    def ensure_retrieved(self, identifier: str) -> str | None:
        """If identifier looks like arXiv, try to fetch it. Returns source_id if citable, else None.

        Never raises — network failures become SOURCE_UNAVAILABLE events.
        """
        # Already known?
        if self.is_citable(identifier):
            return "existing"
        # arXiv ID patterns: arXiv:1234.5678, arxiv:1234.5678, or bare 1234.56789
        import re
        m = re.match(r"^(?:arxiv:)?(\d{4}\.\d{4,5})(?:v\d+)?$", identifier.strip(), re.IGNORECASE)
        if m:
            self.retrieve_arxiv(identifier=f"arXiv:{m.group(1)}")
            return "fetched" if self.is_citable(f"arXiv:{m.group(1)}") else None
        return None

    def search_pubmed(self, *, query: str, max_results: int = 5) -> list[Event]:
        import httpx
        events: list[Event] = []
        try:
            r = httpx.get(
                "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
                params={"db": "pubmed", "term": query, "retmax": max_results, "retmode": "json"},
                timeout=20.0,
            )
            r.raise_for_status()
            ids = r.json().get("esearchresult", {}).get("idlist", [])
        except Exception as exc:
            events.append(self._mark_unavailable(
                identifier=f"pubmed-search:{query[:40]}",
                reason=f"pubmed search failed: {exc}",
                actor_ref="system:source_service",
            ))
            return events
        for pmid in ids:
            events.append(self.retrieve_pubmed(identifier=f"PMID:{pmid}"))
        return events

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
