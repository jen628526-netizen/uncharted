"""FastAPI server: the phone's contact point."""

from __future__ import annotations

import os
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from ..archive.events import Event, EventKind, EventLog, make_event
from ..archive.handoff import build_resume_packet
from ..archive.projections import MissingDependency, ReplayError, apply_event
from ..archive.provenance import Actor, ProvenanceBuilder
from ..archive.store import Store
from ..cli import build_default_registry
from ..config import Settings
from ..discovery.lifecycle import Lifecycle
from ..sync.merge import detect_content_conflict, diff_and_merge


def _require_token(authorization: str = Header(...)) -> str:
    expected = os.environ.get("UNCHARTED_API_TOKEN")
    if not expected:
        raise HTTPException(500, "UNCHARTED_API_TOKEN not set on server")
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Missing bearer token")
    token = authorization.removeprefix("Bearer ").strip()
    if token != expected:
        raise HTTPException(401, "Invalid token")
    return token


class CycleRequest(BaseModel):
    research_question: str


class SyncRequest(BaseModel):
    known_event_ids: list[str]
    client_events: list[Event]


class SyncResponse(BaseModel):
    events: list[Event]
    server_time: str
    total_server_events: int


class CycleResponse(BaseModel):
    stages_run: list[str]
    events: list[Event]
    notes: list[str]


class AnnotationRequest(BaseModel):
    note: str
    subject_id: str | None = None


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    settings.ensure_dirs()
    store = Store(settings.db_path)
    store.create_all()
    log = EventLog(settings.event_log_path)
    registry = build_default_registry()

    app = FastAPI(title="PROJECT UNCHARTED", version="0.1.0")

    @app.get("/")
    async def index():
        return HTMLResponse("""<!DOCTYPE html>
<html><head><meta name="viewport" content="width=device-width, initial-scale=1">
<title>UNCHARTED</title>
<style>body{font-family:system-ui;padding:1rem;max-width:640px;margin:0 auto}
input,button{font-size:1rem;padding:.5rem;margin:.25rem 0}
pre{background:#f4f4f4;padding:1rem;overflow:auto}</style></head>
<body><h1>UNCHARTED</h1>
<p>API running. Set your bearer token below, then use the buttons.</p>
<input id="tok" placeholder="bearer token" type="password" style="width:100%">
<div>
<button onclick="health()">Health</button>
<button onclick="resume()">Resume packet</button>
</div>
<div>
<input id="q" placeholder="research question" style="width:100%">
<button onclick="cycle()">Run cycle</button>
</div>
<div>
<input id="note" placeholder="annotation" style="width:100%">
<button onclick="annotate()">Add annotation</button>
</div>
<pre id="out">Ready.</pre>
<script>
const out = document.getElementById('out');
const tok = () => document.getElementById('tok').value;
async function call(method, path, body) {
  out.textContent = 'Loading...';
  try {
    const r = await fetch(path, {
      method,
      headers: {'Content-Type':'application/json','Authorization':'Bearer ' + tok()},
      body: body ? JSON.stringify(body) : undefined
    });
    const t = await r.text();
    out.textContent = r.status + ' ' + t.slice(0, 4000);
  } catch (e) { out.textContent = 'Error: ' + e; }
}
function health() { call('GET','/api/health'); }
function resume() { call('GET','/api/resume'); }
function cycle() {
  const q = document.getElementById('q').value;
  call('POST','/api/cycles',{research_question:q});
}
function annotate() {
  const note = document.getElementById('note').value;
  call('POST','/api/annotations',{note:note});
}
</script></body></html>""")

    @app.get("/api/health")
    async def health():
        return {"status": "ok", "event_count": log.count()}

    @app.post("/api/sync", response_model=SyncResponse, dependencies=[Depends(_require_token)])
    async def sync(body: SyncRequest):
        server_events = log.read_all()
        conflicts = detect_content_conflict(server_events, body.client_events)
        if conflicts:
            raise HTTPException(409,
                f"Event content conflict: {conflicts[0][0]} ({conflicts[0][1]})")
        result = diff_and_merge(
            server_events=server_events,
            client_events=body.client_events,
            client_known_ids=set(body.known_event_ids),
        )
        if result.new_for_server:
            with store.session() as s:
                try:
                    for e in result.new_for_server:
                        apply_event(s, e)
                except (MissingDependency, ReplayError) as exc:
                    raise HTTPException(500, f"Failed to apply client events: {exc}")
            for e in result.new_for_server:
                log.append(e)
        return SyncResponse(
            events=result.new_for_client,
            server_time=datetime.now(timezone.utc).isoformat(),
            total_server_events=len(result.merged),
        )

    @app.post("/api/cycles", response_model=CycleResponse, dependencies=[Depends(_require_token)])
    async def run_cycle(body: CycleRequest):
        lifecycle = Lifecycle(store, log, registry)
        report = await lifecycle.run_cycle(research_question=body.research_question)
        return CycleResponse(stages_run=report.stages_run,
            events=report.events, notes=report.notes)

    @app.get("/api/resume", dependencies=[Depends(_require_token)])
    async def resume():
        packet = build_resume_packet(store)
        return {
            "packet": {
                "open_ledger_entries": packet.open_ledger_entries,
                "hypotheses_with_skeptic": packet.hypotheses_with_skeptic,
                "known_sources": packet.known_sources,
                "concepts": packet.concepts,
            },
            "markdown": packet.to_markdown(),
        }

    @app.post("/api/annotations", dependencies=[Depends(_require_token)])
    async def add_annotation(body: AnnotationRequest):
        event = make_event(
            actor=Actor.HUMAN, actor_ref="human:phone",
            kind=EventKind.CHRONICLE_ENTRY,
            subject_id=body.subject_id or "annotation",
            payload={"note": body.note, "from": "mobile"},
            provenance=ProvenanceBuilder().note("annotation from mobile client").build(),
        )
        with store.session() as s:
            apply_event(s, event)
        log.append(event)
        return {"event_id": event.event_id}

    return app
