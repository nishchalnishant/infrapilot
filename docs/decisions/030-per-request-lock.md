# 030. Per-request lock around check-and-resume

**Status:** accepted (milestone 7)

## Context
`resume()` read the request status, then invoked the graph. Two simultaneous approvals could both see `needs_approval` and both resume, so a future `apply` could run twice. ADR 015 flagged this.

## Decision
- `RequestLocks`: a dict of `threading.Lock` per request id, created under a guard lock. `resume()` holds the request's lock across the status check and the `invoke`. The loser then sees `done` and gets 409.
- Different requests use different locks, so they don't block each other (tested).
- `create` needs no lock: the id is a fresh UUID nobody else knows.
- Locks are never removed from the dict (a few dozen bytes per request). Fine until it isn't; a bounded LRU or weak values would fix it.

## Why this is not enough for production
An in-process lock only protects threads in one process. With several uvicorn workers or replicas, two approvals can land on different processes and both pass. Options when that matters:
- **SQLite `BEGIN IMMEDIATE` on a row**: a `requests` row with a `status`/version column; a conditional `UPDATE ... WHERE status='needs_approval'` claims the approval atomically (rows affected = 1 wins). Works across processes on one host, and fits the existing SQLite checkpoints.
- **Redis lock** (`SET key NX PX ttl`) for multi-host deployments; needs a TTL and a fencing token so a stalled holder can't act late.
- **Postgres advisory lock** if the checkpointer ever moves to Postgres.
The compare-and-set variant is the better design because it also makes the state transition itself idempotent, not just the critical section.

## Alternatives
- **One global lock**: simplest, but one slow `terraform plan` would block every approval.
- **Optimistic check** (re-read after invoke): too late; the side effect already happened.

## Consequences
- A held lock means the second caller waits for the first request's `invoke` (up to the Terraform timeout) before getting its 409. Acceptable; a `try-acquire` returning 409 immediately is the alternative.
