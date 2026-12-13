"""Run the eval suite: `python -m infrapilot.evals.run [--mode offline|live]`.

offline (default, CI): replay LLM + fake plan runner. Deterministic, free, no key.
live: the real LiteLLMClient. Needs a provider key; exits 0 with a message if none.
Either way the graph is the real one from build_graph(); only its two external
dependencies (LLM, Terraform) are swapped.

Exit code 1 if any metric is outside evals/thresholds.json (offline mode only: live
numbers depend on the model, so live prints the gate result but never fails the build).
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver

from infrapilot.config import get_settings
from infrapilot.evals import EVALS_DIR
from infrapilot.evals.metrics import (
    CaseResult,
    check_thresholds,
    compute_metrics,
    render_markdown,
)
from infrapilot.evals.replay import FakePlanRunner, ReplayLLM
from infrapilot.graph.build import build_graph
from infrapilot.graph.checkpoint import serializer
from infrapilot.intent import IntentClassifier, load_intent_classifier
from infrapilot.llm import LiteLLMClient, LLMClient

PROVIDER_KEYS = (
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "GROQ_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
)


def load_cases(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def observe(state: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    """Reduce a final (or paused) graph state to (outcome, resource type, slots).

    Reads only what the graph exposes: interrupts, `outcome`, `resource_type`, `slots`.
    A clarify pause asked about the resource type means the classifier was undecided.
    """
    pauses = state.get("__interrupt__") or []
    pause = pauses[0].value if pauses else {}
    if pause.get("kind") == "approval":
        outcome = "plan"
    elif pause.get("kind") == "clarify":
        outcome = "clarify"
    else:
        raw = state.get("outcome")
        outcome = str(raw.value if hasattr(raw, "value") else raw or "none")

    if pause.get("kind") == "clarify" and pause.get("field") == "resource_type":
        rtype = "ambiguous"
    elif state.get("resource_type") is None:
        rtype = "unsupported"
    else:
        rtype = str(state["resource_type"])
    return outcome, rtype, dict(state.get("slots") or {})


def run_case(
    case: dict[str, Any],
    llm: LLMClient,
    threshold: float,
    intent: IntentClassifier | None = None,
) -> CaseResult:
    result = CaseResult(
        id=case["id"],
        request=case["request"],
        tags=case["tags"],
        expected_type=case["expected_resource_type"],
        expected_outcome=case["expected_outcome"],
        expected_fields=case["expected_fields"],
    )
    graph = build_graph(
        llm,
        FakePlanRunner(),
        threshold,
        checkpointer=InMemorySaver(serde=serializer()),
        intent=intent,
    )
    config = {"configurable": {"thread_id": case["id"]}}
    start = time.perf_counter()
    try:
        state = graph.invoke({"request": case["request"]}, config)
    except Exception as e:  # a crash is a failed case, not a crashed eval run
        result.error = f"{type(e).__name__}: {e}"[:200]
        result.actual_outcome = "error"
    else:
        result.actual_outcome, result.actual_type, result.actual_fields = observe(state)
    result.latency_ms = (time.perf_counter() - start) * 1000
    return result


class CostMeter:
    """Sums LiteLLM's own cost estimate through a success callback (live mode only)."""

    def __init__(self) -> None:
        self.total = 0.0

    def __call__(self, kwargs, completion_response, start_time, end_time) -> None:
        self.total += float(kwargs.get("response_cost") or 0.0)


def run_suite(
    cases: list[dict[str, Any]],
    mode: str,
    threshold: float,
    meter: CostMeter | None = None,
    intent: IntentClassifier | None = None,
) -> list[CaseResult]:
    results = []
    for case in cases:
        if mode == "offline":
            llm: LLMClient = ReplayLLM(case["recorded_extraction"])
        else:
            s = get_settings()
            llm = LiteLLMClient(
                s.llm_models,
                s.llm_timeout_s,
                s.llm_num_retries,
                backoff_base_s=s.llm_backoff_base_s,
                backoff_cap_s=s.llm_backoff_cap_s,
            )
        before = meter.total if meter else 0.0
        result = run_case(case, llm, threshold, intent)
        if meter:
            result.cost_usd = meter.total - before
        results.append(result)
    return results


def write_results(
    out_dir: Path,
    mode: str,
    metrics: dict[str, float],
    results: list[CaseResult],
    problems: list[str],
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "mode": mode,
        "metrics": metrics,
        "gate_problems": problems,
        "cases": [{**r.__dict__, "failures": r.failures} for r in results],
    }
    (out_dir / "latest.json").write_text(json.dumps(payload, indent=2, default=str) + "\n")
    (out_dir / "latest.md").write_text(render_markdown(mode, metrics, results, problems))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--mode", choices=["offline", "live"], default="offline")
    ap.add_argument("--cases", type=Path, default=EVALS_DIR / "cases.jsonl")
    ap.add_argument(
        "--thresholds",
        type=Path,
        default=None,
        help="default: thresholds.json offline, thresholds.live.json live",
    )
    ap.add_argument("--out", type=Path, default=EVALS_DIR / "results")
    ap.add_argument(
        "--classifier",
        choices=["keyword", "model"],
        default="keyword",
        help="intent classifier: keyword stub (default, CI) or the fine-tuned ONNX model",
    )
    ap.add_argument(
        "--strict",
        action="store_true",
        help="live mode: a missing key or a breached threshold exits 1 (scheduled job)",
    )
    args = ap.parse_args(argv)

    intent = None
    if args.classifier == "model":
        intent = load_intent_classifier(get_settings().intent_model_dir)
        if intent is None:
            print("model classifier unavailable (run `make train export`, uv sync --extra intent)")
            return 2

    meter = None
    if args.mode == "live":
        if not any(os.environ.get(k) for k in PROVIDER_KEYS):
            print("live eval skipped: no LLM provider key in the environment.")
            return 1 if args.strict else 0
        import litellm

        meter = CostMeter()
        litellm.success_callback = [meter]

    cases = load_cases(args.cases)
    threshold = get_settings().classify_threshold
    results = run_suite(cases, args.mode, threshold, meter, intent)
    if meter:
        time.sleep(1)  # callbacks run on a worker thread; let the last ones land
    metrics = compute_metrics(results)
    if meter:
        metrics["cost_per_request_usd"] = meter.total / len(results) if results else 0.0
    thresholds = args.thresholds or EVALS_DIR / (
        "thresholds.live.json" if args.mode == "live" else "thresholds.json"
    )
    problems = check_thresholds(metrics, json.loads(thresholds.read_text()))
    write_results(args.out, args.mode, metrics, results, problems)

    for k, v in metrics.items():
        print(f"{k:32s} {v:.4g}")
    failing = sum(1 for r in results if r.failures)
    print(
        f"{failing} of {len(results)} cases have at least one mismatch (see {args.out}/latest.md)"
    )
    if problems:
        print("GATE FAILED:\n  " + "\n  ".join(problems))
        return 1 if args.mode == "offline" or args.strict else 0
    print("gate passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
