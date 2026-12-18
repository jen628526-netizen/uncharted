"""Minimal CLI."""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from .archive.events import EventLog
from .archive.store import Store
from .config import Settings
from .discovery.lifecycle import Lifecycle
from .models.null_adapter import NullAdapter
from .models.registry import AdapterRegistry


def build_default_registry() -> AdapterRegistry:
    import os
    reg = AdapterRegistry()
    reg.register_adapter("null", NullAdapter())
    default = "null"
    if os.environ.get("GEMINI_API_KEY"):
        from .models.adapters.gemini_adapter import GeminiAdapter
        reg.register_adapter("gemini", GeminiAdapter())
        default = "gemini"
    for role in ("cartographer", "anomaly_hunter", "connection_engine",
                 "hypothesis_generator", "skeptic", "investigator"):
        reg.bind_role(role, default)
    return reg


async def _run(question: str, archive_dir: Path) -> None:
    settings = Settings(archive_dir=archive_dir)
    settings.ensure_dirs()
    store = Store(settings.db_path)
    store.create_all()
    log = EventLog(settings.event_log_path)
    registry = build_default_registry()
    lifecycle = Lifecycle(store, log, registry)
    report = await lifecycle.run_cycle(research_question=question)
    print(f"Ran stages: {report.stages_run}")
    print(f"Emitted {len(report.events)} events")
    print(f"Archive at {archive_dir}")
    print(f"Event log at {settings.event_log_path}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="uncharted")
    parser.add_argument("question", help="research question")
    parser.add_argument("--archive", default="./uncharted_archive")
    args = parser.parse_args()
    asyncio.run(_run(args.question, Path(args.archive)))


if __name__ == "__main__":
    main()
