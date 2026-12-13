"""Metrics store and `GET /metrics` (ADR 033).

Metrics are derived from the same spans that go to Langfuse: a span processor turns
`node.*`, `llm.complete` and request root spans into rows in a small SQLite file,
separate from the LangGraph checkpoints (different lifecycle and writers).
"""

import math
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor

from infrapilot.telemetry import trace_id_to_request_id

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    request_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    status TEXT, outcome TEXT, failure_reason TEXT);
CREATE TABLE IF NOT EXISTS node_latency (
    request_id TEXT NOT NULL, node TEXT NOT NULL, duration_ms REAL NOT NULL, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS llm_calls (
    request_id TEXT NOT NULL, model TEXT, provider TEXT, input_tokens INTEGER,
    output_tokens INTEGER, cost_usd REAL, latency_ms REAL, fallback_attempt INTEGER,
    ts TEXT NOT NULL);
"""


def percentile(values: list[float], pct: float) -> float:
    """Nearest-rank percentile; 0.0 for no data."""
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(pct / 100 * len(ordered)) - 1)]


class MetricsStore:
    def __init__(self, path: str | Path = ":memory:") -> None:
        self.path = str(path)
        self._conn: sqlite3.Connection | None = None
        self._lock = threading.Lock()

    def _db(self) -> sqlite3.Connection:
        if self._conn is None:
            if self.path != ":memory:":
                Path(self.path).parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(self.path, check_same_thread=False)
            self._conn.executescript(SCHEMA)
        return self._conn

    def execute(self, sql: str, args: tuple = ()) -> list[tuple]:
        with self._lock:
            db = self._db()
            rows = db.execute(sql, args).fetchall()
            db.commit()
            return rows

    def record_request(
        self, request_id: str, ts: str, status: str | None, outcome: str | None, reason: str | None
    ) -> None:
        # Upsert: a request is touched once per API call (create, answer, approve).
        self.execute(
            "INSERT INTO requests VALUES (?,?,?,?,?,?) ON CONFLICT(request_id) DO UPDATE SET "
            "updated_at=excluded.updated_at, status=excluded.status, "
            "outcome=excluded.outcome, "
            "failure_reason=COALESCE(excluded.failure_reason, requests.failure_reason)",
            (request_id, ts, ts, status, outcome, reason),
        )

    def record_node(self, request_id: str, node: str, ms: float, ts: str) -> None:
        self.execute("INSERT INTO node_latency VALUES (?,?,?,?)", (request_id, node, ms, ts))

    def record_llm(self, request_id: str, ts: str, **f: Any) -> None:
        self.execute(
            "INSERT INTO llm_calls VALUES (?,?,?,?,?,?,?,?,?)",
            (
                request_id,
                f["model"],
                f["provider"],
                f["input_tokens"],
                f["output_tokens"],
                f["cost_usd"],
                f["latency_ms"],
                f["fallback_attempt"],
                ts,
            ),
        )

    def summary(self, top_failures: int = 5) -> dict[str, Any]:
        per_day = self.execute(
            "SELECT substr(created_at,1,10) d, COUNT(*) FROM requests GROUP BY d ORDER BY d"
        )
        outcomes = self.execute(
            "SELECT COALESCE(outcome, status, 'unknown'), COUNT(*) FROM requests GROUP BY 1"
        )
        nodes: dict[str, list[float]] = {}
        for node, ms in self.execute("SELECT node, duration_ms FROM node_latency"):
            nodes.setdefault(node, []).append(ms)
        total_requests = sum(c for _, c in per_day)
        (cost, tokens_in, tokens_out, calls) = self.execute(
            "SELECT COALESCE(SUM(cost_usd),0), COALESCE(SUM(input_tokens),0), "
            "COALESCE(SUM(output_tokens),0), COUNT(*) FROM llm_calls"
        )[0]
        by_model = self.execute(
            "SELECT model, COUNT(*), SUM(cost_usd) FROM llm_calls GROUP BY model ORDER BY 2 DESC"
        )
        failures = self.execute(
            "SELECT failure_reason, COUNT(*) c FROM requests WHERE failure_reason IS NOT NULL "
            "GROUP BY 1 ORDER BY c DESC LIMIT ?",
            (top_failures,),
        )
        return {
            "total_requests": total_requests,
            "requests_per_day": [{"day": d, "count": c} for d, c in per_day],
            "outcome_mix": {o: c for o, c in outcomes},
            "node_latency_ms": {
                n: {
                    "count": len(v),
                    "p50": round(percentile(v, 50), 2),
                    "p95": round(percentile(v, 95), 2),
                }
                for n, v in sorted(nodes.items())
            },
            "cost": {
                "total_usd": cost,
                "per_request_usd": cost / total_requests if total_requests else 0.0,
                "llm_calls": calls,
                "input_tokens": tokens_in,
                "output_tokens": tokens_out,
                "by_model": [
                    {"model": m, "calls": c, "cost_usd": u or 0.0} for m, c, u in by_model
                ],
            },
            "top_failure_reasons": [{"reason": r, "count": c} for r, c in failures],
        }


def _iso(ns: int | None) -> str:
    return datetime.fromtimestamp((ns or 0) / 1e9, UTC).isoformat(timespec="seconds")


class MetricsSpanProcessor(SpanProcessor):
    """Turns finished spans into metrics rows. Must never break a request."""

    def __init__(self, store: MetricsStore) -> None:
        self.store = store

    def on_end(self, span: ReadableSpan) -> None:
        try:
            self._handle(span)
        except Exception:  # noqa: BLE001 - metrics are best-effort
            import logging

            logging.getLogger("infrapilot.metrics").warning("metrics write failed", exc_info=False)

    def _handle(self, span: ReadableSpan) -> None:
        a = span.attributes or {}
        rid = trace_id_to_request_id(span.context.trace_id)
        ts = _iso(span.end_time)
        if "infrapilot.node" in a:
            self.store.record_node(rid, a["infrapilot.node"], a["infrapilot.duration_ms"], ts)
        elif a.get("infrapilot.llm"):
            self.store.record_llm(
                rid,
                ts,
                model=a["gen_ai.request.model"],
                provider=a["gen_ai.system"],
                input_tokens=a["gen_ai.usage.input_tokens"],
                output_tokens=a["gen_ai.usage.output_tokens"],
                cost_usd=a["infrapilot.cost_usd"],
                latency_ms=a["infrapilot.duration_ms"],
                fallback_attempt=a["infrapilot.fallback_attempt"],
            )
        elif "infrapilot.request_id" in a:
            self.store.record_request(
                rid,
                _iso(span.start_time),
                a.get("infrapilot.status"),
                a.get("infrapilot.outcome"),
                a.get("infrapilot.failure_reason"),
            )


def make_metrics_router(get_store) -> APIRouter:
    router = APIRouter(tags=["metrics"])

    @router.get("/metrics")
    def metrics() -> dict[str, Any]:
        return get_store().summary()

    return router
