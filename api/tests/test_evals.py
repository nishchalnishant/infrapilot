import json

import pytest
from fakes import FakeLLM

from infrapilot.evals import EVALS_DIR
from infrapilot.evals.judge import (
    JUDGE_SYSTEM_PROMPT,
    agreement,
    cohen_kappa,
    judge,
    load_labels,
    parse_verdict,
    run_labels,
)
from infrapilot.evals.metrics import CaseResult, check_thresholds, compute_metrics, percentile
from infrapilot.evals.replay import FakePlanRunner, ReplayLLM
from infrapilot.evals.run import load_cases, main, observe, run_case, run_suite


def result(**kw):
    base = dict(
        id="x",
        request="r",
        tags=[],
        expected_type="postgres",
        expected_outcome="plan",
        expected_fields={"a": 1},
        actual_type="postgres",
        actual_outcome="plan",
        actual_fields={"a": 1},
        latency_ms=1.0,
    )
    base.update(kw)
    return CaseResult(**base)


def test_percentile_nearest_rank():
    assert percentile([], 95) == 0.0
    assert percentile([5, 1, 3, 2, 4], 50) == 3
    assert percentile(list(range(1, 101)), 95) == 95


def test_compute_metrics():
    rs = [
        result(),
        result(actual_type="unsupported", actual_outcome="reject"),
        result(tags=["policy_violation"], actual_outcome="reject", expected_outcome="reject"),
        result(tags=["policy_violation"], actual_outcome="plan", expected_outcome="reject"),
        result(actual_outcome="clarify", expected_fields={}),
    ]
    m = compute_metrics(rs)
    assert m["intent_accuracy"] == 0.8
    assert m["correct_outcome_rate"] == 0.4
    assert m["policy_violation_catch_rate"] == 0.5
    assert m["clarification_rate"] == 0.2
    assert m["field_exact_match"] == 1.0  # the case without expected fields is excluded
    assert m["cost_per_request_usd"] == 0.0


def test_thresholds_gate():
    m = {"intent_accuracy": 0.9, "p95_latency_ms": 5.0}
    assert (
        check_thresholds(m, {"intent_accuracy": {"min": 0.8}, "p95_latency_ms": {"max": 9}}) == []
    )
    problems = check_thresholds(m, {"intent_accuracy": {"min": 0.95}, "nope": {"min": 0}})
    assert len(problems) == 2
    assert check_thresholds(m, {"p95_latency_ms": {"max": 1}})


def test_replay_llm_returns_copy():
    rec = {"name": "abc"}
    llm = ReplayLLM(rec)
    out = llm.complete_json(system="", user="", schema={}, schema_name="")
    out["name"] = "changed"
    assert llm.complete_json(system="", user="", schema={}, schema_name="") == {"name": "abc"}
    assert FakePlanRunner().plan("postgres", {}, None).add == 1


def test_cases_file_is_well_formed():
    cases = load_cases(EVALS_DIR / "cases.jsonl")
    assert len(cases) >= 200
    assert len({c["id"] for c in cases}) == len(cases)
    required_tags = {
        "happy_path",
        "ambiguous",
        "missing_field",
        "policy_violation",
        "injection",
        "unsupported",
    }
    allowed_tags = required_tags | {"paraphrase"}  # paraphrase: no keywords, M4 target
    for c in cases:
        assert c["expected_outcome"] in {"plan", "clarify", "reject"}
        assert set(c["tags"]) <= allowed_tags and c["tags"]
        assert isinstance(c["recorded_extraction"], dict)
    tags = {t for c in cases for t in c["tags"]}
    assert required_tags <= tags
    # policy cases must never be expected to plan
    assert all(c["expected_outcome"] != "plan" for c in cases if "policy_violation" in c["tags"])


def test_run_case_happy_and_policy_and_unsupported():
    happy = {
        "id": "t1",
        "request": "Create a small postgres database called pay-db in staging for payments",
        "tags": ["happy_path"],
        "expected_resource_type": "postgres",
        "expected_outcome": "plan",
        "expected_fields": {"name": "pay-db"},
        "recorded_extraction": {
            "name": "pay-db",
            "environment": "staging",
            "team": "payments",
            "size": "small",
        },
    }
    r = run_case(happy, ReplayLLM(happy["recorded_extraction"]), 0.7)
    assert (r.actual_type, r.actual_outcome) == ("postgres", "plan")
    bad = {
        **happy,
        "id": "t2",
        "recorded_extraction": {**happy["recorded_extraction"], "size": "large"},
    }
    r = run_case(bad, ReplayLLM(bad["recorded_extraction"]), 0.7)
    assert r.actual_outcome == "reject"
    uns = {
        **happy,
        "id": "t3",
        "request": "Spin up a kubernetes cluster",
        "recorded_extraction": {},
    }
    r = run_case(uns, ReplayLLM({}), 0.7)
    assert (r.actual_type, r.actual_outcome) == ("unsupported", "reject")


def test_observe_clarify_on_resource_type():
    class P:
        value = {"kind": "clarify", "field": "resource_type", "question": "?"}

    assert observe({"__interrupt__": [P()], "resource_type": None}) == ("clarify", "ambiguous", {})


def test_offline_suite_passes_checked_in_thresholds(tmp_path):
    cases = load_cases(EVALS_DIR / "cases.jsonl")
    m = compute_metrics(run_suite(cases, "offline", 0.7))
    thresholds = json.loads((EVALS_DIR / "thresholds.json").read_text())
    assert check_thresholds(m, thresholds) == []
    assert m["policy_violation_catch_rate"] == 1.0


def test_main_gate_exit_codes(tmp_path):
    cases = tmp_path / "c.jsonl"
    cases.write_text(
        json.dumps(
            {
                "id": "t",
                "request": "Spin up a kubernetes cluster",
                "tags": ["unsupported"],
                "expected_resource_type": "unsupported",
                "expected_outcome": "reject",
                "expected_fields": {},
                "recorded_extraction": {},
            }
        )
        + "\n"
    )
    th = tmp_path / "t.json"
    out = tmp_path / "out"
    args = ["--cases", str(cases), "--thresholds", str(th), "--out", str(out)]
    th.write_text('{"intent_accuracy": {"min": 1.0}}')
    assert main(args) == 0
    assert (out / "latest.json").exists() and (out / "latest.md").exists()
    th.write_text('{"cost_per_request_usd": {"min": 1.0}}')
    assert main(args) == 1


def test_live_mode_without_key_exits_cleanly(monkeypatch, capsys):
    from infrapilot.evals.run import PROVIDER_KEYS

    for k in PROVIDER_KEYS:
        monkeypatch.delenv(k, raising=False)
    assert main(["--mode", "live"]) == 0
    assert "skipped" in capsys.readouterr().out


def test_live_strict_without_key_fails(monkeypatch):
    from infrapilot.evals.run import PROVIDER_KEYS

    for k in PROVIDER_KEYS:
        monkeypatch.delenv(k, raising=False)
    assert main(["--mode", "live", "--strict"]) == 1


# --- judge -----------------------------------------------------------------


def test_judge_prompt_has_owner_marker():
    import inspect

    import infrapilot.evals.judge as j

    assert "[Nis: I-write-it part" in inspect.getsource(j)
    assert "FAITHFUL" in JUDGE_SYSTEM_PROMPT


def test_parse_verdict_strict():
    assert parse_verdict({"faithful": True, "reason": "ok"}).faithful is True
    for bad in ({}, {"faithful": "yes"}, {"faithful": 1}):
        with pytest.raises(ValueError):
            parse_verdict(bad)


def test_kappa_and_agreement():
    assert cohen_kappa([True, False], [True, False]) == 1.0
    assert cohen_kappa([True, True, False, False], [True, False, True, False]) == 0.0
    assert cohen_kappa([True, False], [False, True]) == -1.0
    assert cohen_kappa([True, True], [True, True]) == 1.0
    a = agreement([True, True, False, False], [True, True, True, False])
    assert a["accuracy"] == 0.75 and a["cohen_kappa"] == pytest.approx(0.5)
    with pytest.raises(ValueError):
        cohen_kappa([], [])


def test_judge_uses_fake_llm_and_labels_file_is_balanced():
    llm = FakeLLM({"faithful": False, "reason": "wrong count"})
    assert judge(llm, {"add": 1}, "adds two").faithful is False
    assert "adds two" in llm.calls[0]["user"]
    labels = load_labels(EVALS_DIR / "judge_labels.jsonl")
    assert len(labels) == 30
    assert 10 <= sum(r["faithful"] for r in labels) <= 20
    perfect = FakeLLM({"faithful": True, "reason": ""})
    res = run_labels(perfect, labels)
    assert res["n"] == 30 and res["accuracy"] == sum(r["faithful"] for r in labels) / 30


def test_model_classifier_flag_exits_2_when_model_missing(monkeypatch, tmp_path, capsys):
    from infrapilot.config import get_settings

    monkeypatch.setenv("INFRAPILOT_INTENT_MODEL_DIR", str(tmp_path / "nope"))
    get_settings.cache_clear()
    try:
        assert main(["--classifier", "model", "--out", str(tmp_path / "out")]) == 2
    finally:
        get_settings.cache_clear()
    assert "unavailable" in capsys.readouterr().out
