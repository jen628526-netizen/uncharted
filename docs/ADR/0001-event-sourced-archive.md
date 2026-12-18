# ADR-0001: Event-Sourced Archive

**Status:** Accepted
**Date:** Session 1 of record

## Context

The Archive must survive model replacement, software upgrades, and
device changes. It must be rebuildable and inspectable by humans.

## Decision

Append-only JSONL event log is the source of truth. SQLite is a
rebuildable index. All state changes are Events with provenance.

## Consequences

- Rebuild from log is always possible (test_rebuild_projection_from_log).
- Any index can be dropped and recreated.
- Events must be immutable; corrections are new events with prev_event_id.
