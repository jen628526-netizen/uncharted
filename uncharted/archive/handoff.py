"""Resume packet: the contract between sessions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select

from .store import ConceptRow, EventRow, LedgerEntryRow, SourceRow, Store


@dataclass
class ResumePacket:
    open_ledger_entries: list[dict[str, Any]] = field(default_factory=list)
    hypotheses_with_skeptic: list[dict[str, Any]] = field(default_factory=list)
    recent_chronicle: list[dict[str, Any]] = field(default_factory=list)
    known_sources: list[dict[str, Any]] = field(default_factory=list)
    concepts: list[dict[str, Any]] = field(default_factory=list)

    def to_markdown(self) -> str:
        lines: list[str] = ["# Resume Packet", ""]
        lines.append("## Open ledger entries")
        for l in self.open_ledger_entries:
            lines.append(f"- [{l['classification']}] {l['title']} (conf={l['confidence']:.2f}, id={l['id']})")
        lines.append("")
        lines.append("## Hypotheses and Skeptic status")
        for h in self.hypotheses_with_skeptic:
            lines.append(f"- {h['hypothesis_id']}: passed={h['skeptic_passed']} objections={len(h['objections'])}")
        lines.append("")
        lines.append("## Known sources")
        for s in self.known_sources:
            lines.append(f"- {s['identifier']} ({s['kind']}, hash={s['content_hash'][:12]}...)")
        lines.append("")
        lines.append("## Concepts in Archive")
        for c in self.concepts:
            lines.append(f"- {c['name']} ({c['domain']})")
        lines.append("")
        lines.append("## Recent chronicle")
        for e in self.recent_chronicle:
            lines.append(f"- [{e['kind']}] {e.get('note', '')}")
        return "\n".join(lines)


def build_resume_packet(store: Store, limit: int = 20) -> ResumePacket:
    packet = ResumePacket()
    with store.session() as s:
        entries = list(s.scalars(select(LedgerEntryRow).order_by(LedgerEntryRow.classification.desc())))
        for e in entries:
            packet.open_ledger_entries.append({
                "id": e.id, "title": e.title,
                "classification": e.classification,
                "confidence": e.confidence,
                "verification_status": e.verification_status,
            })

        hyp_rows = list(s.scalars(select(EventRow).where(EventRow.kind == "hypothesis.created")))
        skeptic_rows = list(s.scalars(select(EventRow).where(EventRow.kind == "chronicle.entry")))
        skeptic_by_hyp: dict[str, list[dict]] = {}
        for sr in skeptic_rows:
            payload = sr.payload or {}
            if "skeptic_passed" in payload:
                fid = payload.get("for_hypothesis")
                if fid:
                    skeptic_by_hyp.setdefault(fid, []).append({
                        "passed": payload["skeptic_passed"],
                        "objections": payload.get("objections", []),
                        "model": (sr.provenance or {}).get("model", "unknown"),
                        "actor_ref": sr.actor_ref,
                    })

        for hr in hyp_rows:
            reviews = skeptic_by_hyp.get(hr.subject_id, [])
            passed = all(r["passed"] for r in reviews) if reviews else False
            objections = [o for r in reviews for o in r["objections"]]
            packet.hypotheses_with_skeptic.append({
                "hypothesis_id": hr.subject_id,
                "statement": (hr.payload or {}).get("statement", ""),
                "skeptic_passed": passed,
                "objections": objections,
                "skeptic_models": list({r.get("model", "unknown") for r in reviews}),
                "skeptic_actors": list({r.get("actor_ref", "") for r in reviews}),
            })

        for src in s.scalars(select(SourceRow)):
            packet.known_sources.append({
                "identifier": src.identifier, "kind": src.kind,
                "content_hash": src.content_hash,
            })

        seen_names: set[str] = set()
        for c in s.scalars(select(ConceptRow)):
            key = (c.name or "").strip().lower()
            if key in seen_names:
                continue
            seen_names.add(key)
            packet.concepts.append({"name": c.name, "domain": c.domain})

        recent = list(s.scalars(
            select(EventRow).where(EventRow.kind == "chronicle.entry")
            .order_by(EventRow.ts.desc()).limit(limit)
        ))
        for r in recent:
            packet.recent_chronicle.append({
                "kind": r.kind, "note": (r.payload or {}).get("note", ""),
            })

    return packet
