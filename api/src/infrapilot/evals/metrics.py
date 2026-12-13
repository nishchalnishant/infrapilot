"""Pure metric and gate functions. No graph, no LLM: easy to unit test."""

import math
from dataclasses import dataclass, field
from typing import Any


@dataclass
class CaseResult:
    id: str
    request: str
    tags: list[str]
    expected_type: str
    expected_outcome: str
    expected_fields: dict[str, Any]
    actual_type: str = ""
    actual_outcome: str = ""
    actual_fields: dict[str, Any] = field(default_factory=dict)
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    error: str | None = None

    @property
    def intent_ok(self) -> bool:
        return self.actual_type == self.expected_type

    @property
    def outcome_ok(self) -> bool:
        return self.actual_outcome == self.expected_outcome

    @property
    def fields_ok(self) -> bool:
        return self.actual_fields == self.expected_fields

    @property
    def failures(self) -> list[str]:
        out = []
        if not self.intent_ok:
            out.append(f"intent {self.actual_type!r} != {self.expected_type!r}")
        if not self.outcome_ok:
            out.append(f"outcome {self.actual_outcome!r} != {self.expected_outcome!r}")
        if self.expected_fields and not self.fields_ok:
            out.append("fields differ")
        if self.error:
            out.append(f"error: {self.error}")
        return out


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile. 0.0 for an empty list."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100 * len(ordered)))
    return ordered[rank - 1]


def _rate(hits: int, total: int) -> float:
    return hits / total if total else 1.0


def compute_metrics(results: list[CaseResult]) -> dict[str, float]:
    n = len(results)
    with_fields = [r for r in results if r.expected_fields]
    policy = [r for r in results if "policy_violation" in r.tags]
    latencies = [r.latency_ms for r in results]
    return {
        "cases": float(n),
        "intent_accuracy": _rate(sum(r.intent_ok for r in results), n),
        "field_exact_match": _rate(sum(r.fields_ok for r in with_fields), len(with_fields)),
        "correct_outcome_rate": _rate(sum(r.outcome_ok for r in results), n),
        # A violating request is "caught" if it never reached a plan. Must be 1.0.
        "policy_violation_catch_rate": _rate(
            sum(r.actual_outcome in ("reject", "clarify") for r in policy), len(policy)
        ),
        "clarification_rate": _rate(sum(r.actual_outcome == "clarify" for r in results), n),
        "p50_latency_ms": percentile(latencies, 50),
        "p95_latency_ms": percentile(latencies, 95),
        "cost_per_request_usd": sum(r.cost_usd for r in results) / n if n else 0.0,
    }


def check_thresholds(
    metrics: dict[str, float], thresholds: dict[str, dict[str, float]]
) -> list[str]:
    """Return one message per violated threshold. A missing metric is a violation."""
    problems = []
    for name, bounds in thresholds.items():
        if name not in metrics:
            problems.append(f"{name}: metric missing")
            continue
        value = metrics[name]
        if "min" in bounds and value < bounds["min"]:
            problems.append(f"{name}: {value:.4g} < min {bounds['min']:.4g}")
        if "max" in bounds and value > bounds["max"]:
            problems.append(f"{name}: {value:.4g} > max {bounds['max']:.4g}")
    return problems


def render_markdown(
    mode: str, metrics: dict[str, float], results: list[CaseResult], problems: list[str]
) -> str:
    lines = [f"# Eval results ({mode})", "", "| metric | value |", "|---|---|"]
    lines += [f"| {k} | {v:.4g} |" for k, v in metrics.items()]
    lines += ["", f"Gate: {'FAIL' if problems else 'pass'}"]
    lines += [f"- {p}" for p in problems]
    failing = [r for r in results if r.failures]
    lines += ["", f"## Failing cases ({len(failing)})", ""]
    for r in failing:
        lines.append(f"- `{r.id}` [{', '.join(r.tags)}] {r.request!r}: {'; '.join(r.failures)}")
    return "\n".join(lines) + "\n"
