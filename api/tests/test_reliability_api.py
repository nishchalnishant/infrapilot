"""Milestone 7: locks, error mapping, crash recovery and a provider-failure chaos run.

All unit tests: fakes and a monkeypatched litellm.completion, no network.
"""

import json
import threading
import time
from types import SimpleNamespace

import litellm
import pytest
from fakes import FakeLLM, FakeRunner
from fastapi.testclient import TestClient

from infrapilot import llm as llm_module
from infrapilot.graph import build as build_module
from infrapilot.graph.build import build_graph
from infrapilot.graph.checkpoint import open_checkpointer
from infrapilot.llm import LiteLLMClient
from infrapilot.main import create_app
from infrapilot.reliability import LLMTimeoutError, LLMUnavailableError
from infrapilot.terraform import TerraformCommandError, TerraformTimeoutError

SLOTS = {"name": "payments-db", "environment": "staging", "team": "payments", "size": "small"}
NO_NAME = {k: v for k, v in SLOTS.items() if k != "name"}
REQUEST = "Postgres in staging for payments, small"


def app_client(graph):
    return TestClient(create_app(checks=[], graph_factory=lambda: graph))


def make_graph(tmp_path, llm, runner=None, db="cp.sqlite"):
    return build_graph(
        llm, runner or FakeRunner(), 0.7, checkpointer=open_checkpointer(tmp_path / db)
    )


# --- per-request lock (ADR 030) ---


class SlowResume:
    """Delegates to a real graph; resuming sleeps so a second caller overlaps it."""

    def __init__(self, graph):
        self.graph = graph
        self.resumes = 0

    def invoke(self, input_, config=None, **kw):
        if not isinstance(input_, dict):  # a Command: resume
            self.resumes += 1
            time.sleep(0.3)
        return self.graph.invoke(input_, config, **kw)

    def __getattr__(self, name):
        return getattr(self.graph, name)


def test_two_simultaneous_approvals_run_once(tmp_path):
    runner = FakeRunner()
    graph = SlowResume(make_graph(tmp_path, FakeLLM(SLOTS), runner))
    client = app_client(graph)
    rid = client.post("/requests", json={"request": REQUEST}).json()["id"]

    barrier = threading.Barrier(2)
    codes: list[int] = []

    def approve():
        barrier.wait()
        r = client.post(f"/requests/{rid}/approve", json={"approved": True})
        codes.append(r.status_code)

    threads = [threading.Thread(target=approve) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]

    assert sorted(codes) == [200, 409]
    assert graph.resumes == 1
    assert len(runner.calls) == 1  # planned once at create, never again


class MeetingResume(SlowResume):
    """Each resume waits until the other is also inside resume. If per-request
    locks serialised different requests, the barrier would time out."""

    def __init__(self, graph):
        super().__init__(graph)
        self.barrier = threading.Barrier(2, timeout=10)
        self.met = 0

    def invoke(self, input_, config=None, **kw):
        if not isinstance(input_, dict):
            self.barrier.wait()  # raises BrokenBarrierError if not concurrent
            self.met += 1
        return self.graph.invoke(input_, config, **kw)


def test_different_requests_do_not_block_each_other(tmp_path):
    # Deterministic: no wall-clock bound (a slow CI runner broke the old 0.55s limit).
    graph = MeetingResume(make_graph(tmp_path, FakeLLM(SLOTS)))
    client = app_client(graph)
    ids = [client.post("/requests", json={"request": REQUEST}).json()["id"] for _ in range(2)]
    codes: list[int] = []
    ts = [
        threading.Thread(
            target=lambda i=i: codes.append(
                client.post(f"/requests/{i}/approve", json={"approved": True}).status_code
            )
        )
        for i in ids
    ]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert graph.met == 2
    assert codes == [200, 200]


# --- error mapping (ADR 031) ---


class RaisingLLM:
    def __init__(self, error):
        self.error = error

    def complete_json(self, **_):
        raise self.error


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (LLMUnavailableError([("a", "Timeout"), ("b", "InternalServerError")]), 503),
        (LLMTimeoutError([("a", "Timeout")]), 504),
        (TerraformTimeoutError("terraform plan timed out after 1s"), 504),
        (TerraformCommandError("terraform plan failed:\nsecret stderr"), 502),
    ],
)
def test_domain_errors_become_clean_http_errors(tmp_path, error, status):
    client = app_client(make_graph(tmp_path, RaisingLLM(error)))
    r = client.post("/requests", json={"request": REQUEST})
    assert r.status_code == status
    body = r.json()
    assert list(body) == ["detail"]
    assert "Traceback" not in r.text and "secret stderr" not in r.text and "a:" not in r.text


def test_llm_failure_on_resume_is_mapped_and_request_stays_resumable(tmp_path):
    llm = FakeLLM([NO_NAME, SLOTS])
    graph = make_graph(tmp_path, llm)
    client = app_client(graph)
    rid = client.post("/requests", json={"request": REQUEST}).json()["id"]
    original = llm.complete_json
    state = {"fail": True}

    def flaky(**kw):
        if state["fail"]:
            state["fail"] = False
            raise LLMUnavailableError([("a", "Timeout")])
        return original(**kw)

    llm.complete_json = flaky
    r = client.post(f"/requests/{rid}/answer", json={"answer": "payments-db"})
    assert r.status_code == 503
    # The lock was released; the crashed request says so instead of claiming "done".
    assert client.get(f"/requests/{rid}").json()["status"] == "failed"
    assert client.post(f"/requests/{rid}/approve", json={"approved": True}).status_code == 409
    # Retry continues from the checkpoint: the answer is kept, no second question.
    again = client.post(f"/requests/{rid}/retry")
    assert again.status_code == 200
    assert again.json()["status"] == "needs_approval"
    assert again.json()["resource"]["name"] == "payments-db"


def test_unknown_errors_are_not_swallowed(tmp_path):
    client = TestClient(
        create_app(
            checks=[], graph_factory=lambda: make_graph(tmp_path, RaisingLLM(KeyError("x")))
        ),
        raise_server_exceptions=False,
    )
    assert client.post("/requests", json={"request": REQUEST}).status_code == 500


# --- crash mid-run, resume without redoing earlier nodes ---


def test_crash_in_a_node_resumes_from_the_failed_node(tmp_path, monkeypatch):
    classify_runs = []
    real_classify = build_module.classify

    def counting_classify(state):
        classify_runs.append(1)
        return real_classify(state)

    monkeypatch.setattr(build_module, "classify", counting_classify)

    class CrashOnce:
        def __init__(self):
            self.calls = 0

        def complete_json(self, **_):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("process died")
            return SLOTS

    llm = CrashOnce()
    graph = make_graph(tmp_path, llm)
    cfg = {"configurable": {"thread_id": "t1"}}
    with pytest.raises(RuntimeError, match="process died"):
        graph.invoke({"request": REQUEST}, cfg)
    assert classify_runs == [1]

    # New graph on the same SQLite file = restarted server. `None` input = continue
    # from the last checkpoint, at the node that failed.
    graph2 = make_graph(tmp_path, llm)
    graph2.invoke(None, cfg)
    assert classify_runs == [1]  # classify was not re-run
    assert llm.calls == 3  # slots, retry, then the summarise call
    assert graph2.get_state(cfg).values["plan"]["add"] == 1


# --- chaos: provider 1 dies mid-run, provider 2 finishes it ---


def test_provider_dying_mid_run_is_covered_by_the_fallback(tmp_path, monkeypatch):
    served: list[str] = []
    gemini_ok_calls = {"left": 1}  # healthy for the first call only

    def fake_completion(**kw):
        model = kw["model"]
        if model == "gemini/x":
            if gemini_ok_calls["left"] == 0:
                raise litellm.Timeout("down", model=model, llm_provider="gemini")
            gemini_ok_calls["left"] -= 1
            payload = NO_NAME  # first extraction misses the name -> clarify
        else:
            payload = SLOTS
        served.append(model)
        msg = SimpleNamespace(content=json.dumps(payload))
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

    monkeypatch.setattr(llm_module.litellm, "completion", fake_completion)
    llm = LiteLLMClient(["gemini/x", "groq/y"], timeout_s=1, num_retries=1, sleep=lambda s: None)
    runner = FakeRunner()
    client = app_client(make_graph(tmp_path, llm, runner))

    body = client.post("/requests", json={"request": REQUEST}).json()
    assert body["status"] == "needs_answer"
    assert llm.last_model == "gemini/x" and llm.fallbacks == []

    body = client.post(f"/requests/{body['id']}/answer", json={"answer": "payments-db"}).json()
    assert body["status"] == "needs_approval"
    assert body["resource"]["name"] == "payments-db"
    assert served == ["gemini/x", "groq/y", "groq/y"]  # last = summarise
    assert llm.last_model == "groq/y"
    assert llm.fallbacks == [("gemini/x", "Timeout")] * 2  # slots and summarise
    done = client.post(f"/requests/{body['id']}/approve", json={"approved": True}).json()
    assert done["approval"] == "approved"
