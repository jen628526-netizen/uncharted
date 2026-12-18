"""Configuration. All provider keys via environment, never in code."""

from __future__ import annotations

import os
from pathlib import Path

from pydantic import BaseModel, Field


def default_archive_dir() -> Path:
    env = os.environ.get("UNCHARTED_ARCHIVE_DIR")
    if env:
        return Path(env)
    android = os.environ.get("ANDROID_PRIVATE")
    if android:
        return Path(android) / "uncharted_archive"
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / "uncharted" / "archive"
    return Path.home() / ".local" / "share" / "uncharted" / "archive"


class Settings(BaseModel):
    archive_dir: Path = Field(default_factory=default_archive_dir)
    db_filename: str = "uncharted.db"
    event_log_filename: str = "events.jsonl"

    model_config = {"arbitrary_types_allowed": True}

    @property
    def db_path(self) -> Path:
        return self.archive_dir / self.db_filename

    @property
    def event_log_path(self) -> Path:
        return self.archive_dir / self.event_log_filename

    def ensure_dirs(self) -> None:
        self.archive_dir.mkdir(parents=True, exist_ok=True)


def default_settings() -> Settings:
    return Settings()
