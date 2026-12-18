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
    if os.environ.get("GROQ_API_KEY"):
        from .models.adapters.groq_adapter import GroqAdapter
        reg.register_adapter("groq", GroqAdapter())
    for role in ("cartographer", "anomaly_hunter", "connection_engine",
                 "hypothesis_generator", "investigator"):
        reg.bind_role(role, default)
    # Skeptic uses Groq if available (provider independence), else falls back to default
    skeptic_adapter = "groq" if os.environ.get("GROQ_API_KEY") else default
    reg.bind_role("skeptic", skeptic_adapter)
    import logging
    logging.getLogger("uvicorn.error").info(
        "AdapterRegistry: default=%s skeptic=%s gemini_key=%s groq_key=%s",
        default, skeptic_adapter,
        bool(os.environ.get("GEMINI_API_KEY")),
        bool(os.environ.get("GROQ_API_KEY")),
    )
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
