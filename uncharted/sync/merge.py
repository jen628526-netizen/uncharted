"""Event log merge protocol."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from ..archive.events import Event


def merge_event_logs(*logs: Iterable[Event]) -> list[Event]:
    seen: dict[str, Event] = {}
    for log in logs:
        for e in log:
            if e.event_id not in seen:
                seen[e.event_id] = e
    return sorted(seen.values(), key=lambda e: (e.ts, e.event_id))


def detect_content_conflict(server_events: list[Event],
                             client_events: list[Event]) -> list[tuple[str, str]]:
    server_by_id = {e.event_id: e for e in server_events}
    conflicts: list[tuple[str, str]] = []
    for ce in client_events:
        se = server_by_id.get(ce.event_id)
        if se is None:
            continue
        if se.to_jsonl() != ce.to_jsonl():
            conflicts.append((ce.event_id, "same event_id, different content"))
    return conflicts


@dataclass
class MergeResult:
    merged: list[Event] = field(default_factory=list)
    new_for_client: list[Event] = field(default_factory=list)
    new_for_server: list[Event] = field(default_factory=list)


def diff_and_merge(server_events: list[Event], client_events: list[Event],
                    client_known_ids: set[str]) -> MergeResult:
    merged = merge_event_logs(server_events, client_events)
    server_ids = {e.event_id for e in server_events}
    new_for_client = [e for e in merged if e.event_id not in client_known_ids]
    new_for_server = [e for e in client_events if e.event_id not in server_ids]
    return MergeResult(merged=merged, new_for_client=new_for_client,
                       new_for_server=new_for_server)
