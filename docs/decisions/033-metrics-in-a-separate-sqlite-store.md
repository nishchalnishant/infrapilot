# 033. Metrics in a separate SQLite file, written from spans

**Status:** accepted (milestone 6)

## Context
`/metrics` needs requests per day, outcome mix, per-node p50/p95, cost and failure reasons. ADR 015 deferred a requests table to this milestone. LangGraph checkpoints hold state, not queryable history.

## Decision
A small SQLite file (`INFRAPILOT_METRICS_DB`, default `.data/metrics.sqlite`) with `requests`, `node_latency` and `llm_calls`. A `MetricsSpanProcessor` fills it from the same spans that are exported, so there is one instrumentation path. Writes are best-effort: failure to record never fails a request. Percentiles use nearest rank, computed in Python.

## Alternatives
- **Tables inside the checkpoint DB**: one file, but couples our schema to LangGraph's lifecycle and locking; wiping checkpoints would wipe history.
- **Query Langfuse/OTel backend**: no extra store, but `/metrics` would then fail without the backend, and it can't be tested offline.
- **Prometheus metrics**: good for ops, poor for per-request cost and failure reasons.

## Consequences
- Metrics survive checkpoint resets and work offline.
- Single-writer SQLite with a lock; fine for one API process, not for many replicas.
- Percentiles load all rows; fine at this scale, needs SQL aggregation or rollups later.
