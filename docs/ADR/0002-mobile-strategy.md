# ADR-0002: Mobile Strategy — Split Runtime

**Status:** Proposed
**Date:** Session 4 of record

## Decision

Split runtime: server does compute (holds provider keys, runs cycles);
phone is a first-class client (holds full Archive copy, reviews, annotates,
requests cycles). Sync unit is the event log.

## Consequences

- No provider keys on device.
- Phone works offline for review.
- Archive recoverable from either device.
- Python codebase unchanged.
