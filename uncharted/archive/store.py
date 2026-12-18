"""SQLite index over the event log. Rebuildable from JSONL."""

from __future__ import annotations

import os

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from sqlalchemy import (
    JSON, Column, Float, ForeignKey, Integer, String, Text,
    create_engine, event,
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


class EventRow(Base):
    __tablename__ = "events"
    event_id = Column(String, primary_key=True)
    ts = Column(String, nullable=False, index=True)
    actor = Column(String, nullable=False)
    actor_ref = Column(String, nullable=False)
    kind = Column(String, nullable=False, index=True)
    subject_id = Column(String, nullable=False, index=True)
    payload = Column(JSON, nullable=False)
    prev_event_id = Column(String, nullable=True)
    provenance = Column(JSON, nullable=False)
    confidence_effect = Column(String, nullable=False)


class ConceptRow(Base):
    __tablename__ = "concepts"
    id = Column(String, primary_key=True)
    name = Column(String, nullable=False, index=True)
    aliases = Column(JSON, default=list)
    domain = Column(String, nullable=True)
    definition = Column(Text, nullable=True)
    first_event_id = Column(String, ForeignKey("events.event_id"), nullable=False)


class AssertionRow(Base):
    __tablename__ = "assertions"
    id = Column(String, primary_key=True)
    subject_concept = Column(String, ForeignKey("concepts.id"), nullable=False)
    predicate = Column(String, nullable=False)
    object_ref = Column(String, nullable=False)
    status = Column(String, nullable=False)
    confidence = Column(Float, nullable=False)
    confidence_method = Column(String, nullable=True)
    created_event = Column(String, ForeignKey("events.event_id"), nullable=False)
    last_event = Column(String, ForeignKey("events.event_id"), nullable=False)


class AssertionEvidenceRow(Base):
    __tablename__ = "assertion_evidence"
    id = Column(Integer, primary_key=True, autoincrement=True)
    assertion_id = Column(String, ForeignKey("assertions.id"), nullable=False, index=True)
    evidence_id = Column(String, nullable=False)
    polarity = Column(String, nullable=False)


class SourceRow(Base):
    __tablename__ = "sources"
    id = Column(String, primary_key=True)
    kind = Column(String, nullable=False)
    identifier = Column(String, nullable=False, index=True)
    title = Column(String, nullable=True)
    authors = Column(JSON, default=list)
    year = Column(Integer, nullable=True)
    retrieved_at = Column(String, nullable=False)
    content_hash = Column(String, nullable=False)
    retrieval_method = Column(String, nullable=False)
    local_path = Column(String, nullable=True)


class LedgerEntryRow(Base):
    __tablename__ = "ledger_entries"
    id = Column(String, primary_key=True)
    title = Column(String, nullable=False)
    research_question_id = Column(String, nullable=True)
    description = Column(Text, nullable=True)
    classification = Column(Integer, nullable=False, default=1)
    confidence = Column(Float, nullable=False, default=0.0)
    verification_status = Column(String, nullable=False, default="none")
    created_event = Column(String, ForeignKey("events.event_id"), nullable=False)
    last_event = Column(String, ForeignKey("events.event_id"), nullable=False)


class LedgerHistoryRow(Base):
    __tablename__ = "ledger_history"
    id = Column(Integer, primary_key=True, autoincrement=True)
    ledger_id = Column(String, ForeignKey("ledger_entries.id"), nullable=False, index=True)
    classification = Column(Integer, nullable=False)
    event_id = Column(String, ForeignKey("events.event_id"), nullable=False)
    justification = Column(Text, nullable=True)


class Store:
    def __init__(self, db_path: Path) -> None:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        turso_url = os.environ.get("TURSO_DATABASE_URL")
        turso_token = os.environ.get("TURSO_AUTH_TOKEN")
        if turso_url and turso_token:
            self._engine = create_engine(
                f"sqlite+libsql://{turso_url.removeprefix('libsql://')}?secure=true",
                connect_args={"auth_token": turso_token},
                future=True,
            )
        else:
            self._engine = create_engine(f"sqlite:///{db_path}", future=True)

        @event.listens_for(self._engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        self._Session = sessionmaker(bind=self._engine, expire_on_commit=False, future=True)

    def create_all(self) -> None:
        Base.metadata.create_all(self._engine)

    def drop_all(self) -> None:
        Base.metadata.drop_all(self._engine)

    @contextmanager
    def session(self) -> Iterator[Session]:
        s = self._Session()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()
