from datetime import datetime, timezone, timedelta

from uncharted.archive.events import EventKind, make_event
from uncharted.archive.provenance import Actor
from uncharted.sync.merge import (
    detect_content_conflict, diff_and_merge, merge_event_logs,
)


def _e(eid: str, ts: datetime, note: str = ""):
    return make_event(actor=Actor.SYSTEM, actor_ref="test",
        kind=EventKind.CHRONICLE_ENTRY, subject_id=eid, payload={"note": note}
    ).model_copy(update={"event_id": eid, "ts": ts})


T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_merge_disjoint_logs():
    a = [_e("a1", T0), _e("a2", T0 + timedelta(seconds=1))]
    b = [_e("b1", T0 + timedelta(seconds=2))]
    merged = merge_event_logs(a, b)
    assert [e.event_id for e in merged] == ["a1", "a2", "b1"]


def test_merge_dedupes_by_event_id():
    e1 = _e("same", T0)
    merged = merge_event_logs([e1], [e1])
    assert len(merged) == 1


def test_merge_is_deterministic():
    a = [_e("a1", T0)]
    b = [_e("b1", T0)]
    m1 = merge_event_logs(a, b)
    m2 = merge_event_logs(b, a)
    assert [e.event_id for e in m1] == [e.event_id for e in m2]


def test_detect_content_conflict_on_same_id_different_payload():
    e1 = _e("shared", T0, note="from server")
    e2 = _e("shared", T0, note="from client")
    conflicts = detect_content_conflict([e1], [e2])
    assert len(conflicts) == 1
    assert conflicts[0][0] == "shared"


def test_detect_no_conflict_when_content_matches():
    e1 = _e("shared", T0, note="same")
    assert detect_content_conflict([e1], [e1]) == []


def test_diff_and_merge_identifies_new_for_client():
    server = [_e("s1", T0), _e("s2", T0 + timedelta(seconds=1))]
    client = [_e("c1", T0 + timedelta(seconds=2))]
    result = diff_and_merge(server_events=server, client_events=client,
        client_known_ids={"s1"})
    assert {e.event_id for e in result.new_for_client} == {"s2", "c1"}
    assert {e.event_id for e in result.new_for_server} == {"c1"}
    assert len(result.merged) == 3


def test_diff_and_merge_no_new_events():
    server = [_e("s1", T0)]
    client = [_e("s1", T0)]
    result = diff_and_merge(server, client, client_known_ids={"s1"})
    assert result.new_for_client == []
    assert result.new_for_server == []
