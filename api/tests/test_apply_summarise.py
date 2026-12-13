"""summarise, apply and cleanup nodes, plus the LocalStack guard in the real runner."""

import json
from pathlib import Path

import pytest
from fakes import FakeLLM, FakeRunner
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from infrapilot.graph.apply import make_apply, make_cleanup, remove_workdir
from infrapilot.graph.build import build_graph
from infrapilot.graph.checkpoint import serializer
from infrapilot.graph.state import Outcome
from infrapilot.graph.summarise import make_summarise
from infrapilot.pricing import monthly_cost_usd
from infrapilot.terraform import TerraformError, TerraformRunner, ensure_localstack

PLAN = {"add": 1, "change": 0, "destroy": 0, "resources": [{"address": "aws_x.y"}]}
S3 = {"name": "payments-files", "environment": "staging", "team": "payments"}
PG = {"name": "payments-db", "environment": "staging", "team": "payments", "size": "small"}


class BoomLLM:
    def complete_json(self, **_):
        raise RuntimeError("provider down")


def test_price_table():
    assert monthly_cost_usd("postgres", {"size": "small"}) == 15.0
    assert monthly_cost_usd("s3_bucket", {}) == 0.0
    assert monthly_cost_usd("postgres", {"size": "huge"}) is None


def test_summarise_uses_llm_text_and_table_cost():
    llm = FakeLLM({"summary": "One database will be created.", "cost": 1})
    out = make_summarise(llm)(
        {"resource_type": "postgres", "resource": {"size": "medium"}, "plan": PLAN}
    )
    assert out == {"summary": "One database will be created.", "cost_usd_month": 55.0}
    assert "request" not in llm.calls[0]["user"]  # the model sees the plan, not the request


@pytest.mark.parametrize("llm", [BoomLLM(), FakeLLM({"summary": "  "}), FakeLLM({"oops": 1})])
def test_summarise_falls_back_when_llm_fails_or_returns_junk(llm):
    out = make_summarise(llm)(
        {"resource_type": "postgres", "resource": {"size": "small"}, "plan": PLAN}
    )
    assert "add 1" in out["summary"] and "aws_x.y" in out["summary"] and "$15" in out["summary"]
    assert out["cost_usd_month"] == 15.0


def test_apply_only_after_approval():
    runner = FakeRunner()
    node = make_apply(runner)
    assert node({"resource_type": "s3_bucket", "workdir": "/x", "approval": "rejected"}) == {}
    assert runner.apply_calls == []
    out = node({"resource_type": "s3_bucket", "workdir": "/x", "approval": "approved"})
    assert out == {"applied": True, "outcome": Outcome.APPLIED}
    assert runner.apply_calls[0]["stack"] == "s3_bucket"


def test_apply_is_idempotent_on_rerun():
    runner = FakeRunner()
    state = {"resource_type": "s3_bucket", "workdir": "/x", "approval": "approved", "applied": True}
    assert make_apply(runner)(state) == {}
    assert runner.apply_calls == []


def test_apply_refuses_stacks_localstack_cannot_run():
    runner = FakeRunner()
    out = make_apply(runner)({"resource_type": "postgres", "workdir": "/x", "approval": "approved"})
    assert out["outcome"] is Outcome.ERROR
    assert runner.apply_calls == []


def test_apply_failure_becomes_error_outcome():
    runner = FakeRunner(apply_error=TerraformError("boom"))
    out = make_apply(runner)(
        {"resource_type": "s3_bucket", "workdir": "/x", "approval": "approved"}
    )
    assert out["outcome"] is Outcome.ERROR and "boom" in out["reason"]


def test_cleanup_removes_only_our_workdirs(tmp_path):
    ours = tmp_path / "infrapilot-abc"
    ours.mkdir()
    (ours / "plan.bin").write_text("x")
    other = tmp_path / "precious"
    other.mkdir()
    make_cleanup(str(tmp_path))({"workdir": str(ours)})
    assert not ours.exists()
    remove_workdir(str(other), str(tmp_path))
    assert other.exists()
    remove_workdir(str(tmp_path), str(tmp_path.parent))  # a root itself is never removed
    assert tmp_path.exists()


@pytest.mark.parametrize("url", ["https://s3.amazonaws.com", "http://10.0.0.5:4566", "http://x"])
def test_guard_refuses_non_localstack_endpoints(url):
    with pytest.raises(TerraformError, match="not LocalStack"):
        ensure_localstack(url)


@pytest.mark.parametrize("url", ["http://localhost:4566", "http://localstack:4566"])
def test_guard_allows_localstack(url):
    ensure_localstack(url)


def _saved_plan(tmp_path: Path, endpoint: str) -> Path:
    stack = tmp_path / "infra/stacks/s3_bucket"
    stack.mkdir(parents=True)
    (stack / "plan.bin").write_text("x")
    (stack / "terraform.tfvars.json").write_text(json.dumps({"localstack_endpoint": endpoint}))
    return tmp_path


def test_runner_refuses_apply_when_plan_was_made_for_a_real_endpoint(tmp_path, monkeypatch):
    runner = TerraformRunner(terraform_bin="/nonexistent")
    called = []
    monkeypatch.setattr(runner, "_run", lambda *a, **k: called.append(a))
    with pytest.raises(TerraformError, match="not LocalStack"):
        runner.apply("s3_bucket", _saved_plan(tmp_path, "https://s3.amazonaws.com"))
    assert called == []


def test_runner_refuses_apply_with_a_real_runner_endpoint(tmp_path, monkeypatch):
    runner = TerraformRunner(localstack_url="https://s3.amazonaws.com")
    monkeypatch.setattr(runner, "_run", lambda *a, **k: pytest.fail("ran terraform"))
    with pytest.raises(TerraformError, match="not LocalStack"):
        runner.apply("s3_bucket", _saved_plan(tmp_path, "http://localhost:4566"))


def test_runner_refuses_apply_for_postgres_and_without_a_plan(tmp_path):
    runner = TerraformRunner()
    with pytest.raises(TerraformError, match="not allowed"):
        runner.apply("postgres", tmp_path)
    with pytest.raises(TerraformError, match="no saved plan"):
        runner.apply("s3_bucket", tmp_path)


def test_runner_applies_the_saved_plan_with_fake_creds(tmp_path, monkeypatch):
    runner = TerraformRunner()
    seen = {}
    monkeypatch.setattr(
        runner, "_run", lambda args, cwd, env=None: seen.update(args=args, env=env) or "ok"
    )
    runner.apply("s3_bucket", _saved_plan(tmp_path, "http://localhost:4566"))
    assert seen["args"][-1] == "plan.bin" and seen["args"][0] == "apply"
    assert seen["env"]["AWS_ACCESS_KEY_ID"] == "test"


def test_full_graph_s3_approve_applies_and_cleans_up(tmp_path):
    runner = FakeRunner()
    graph = build_graph(
        FakeLLM(S3),
        runner,
        0.7,
        checkpointer=InMemorySaver(serde=serializer()),
        work_root=str(tmp_path),
    )
    cfg = {"configurable": {"thread_id": "t1"}}
    state = graph.invoke({"request": "an s3 bucket for payments in staging"}, cfg)
    assert state["__interrupt__"][0].value["kind"] == "approval"
    assert state["summary"] and state["cost_usd_month"] == 0.0
    workdir = Path(state["workdir"])
    workdir.mkdir(exist_ok=True)  # the fake runner writes nothing
    final = graph.invoke(Command(resume={"approved": True}), cfg)
    assert final["outcome"] is Outcome.APPLIED and final["applied"] is True
    assert len(runner.apply_calls) == 1
    assert not workdir.exists()


def test_full_graph_reject_never_applies_and_cleans_up(tmp_path):
    runner = FakeRunner()
    graph = build_graph(
        FakeLLM(S3),
        runner,
        0.7,
        checkpointer=InMemorySaver(serde=serializer()),
        work_root=str(tmp_path),
    )
    cfg = {"configurable": {"thread_id": "t2"}}
    state = graph.invoke({"request": "an s3 bucket for payments in staging"}, cfg)
    workdir = Path(state["workdir"])
    workdir.mkdir(exist_ok=True)
    final = graph.invoke(Command(resume={"approved": False}), cfg)
    assert final["approval"] == "rejected" and runner.apply_calls == []
    assert not workdir.exists()
