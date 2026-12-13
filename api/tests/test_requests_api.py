"""HTTP tests for /requests: the graph behind it uses a fake LLM, a fake runner and a
real SQLite checkpointer in a temp dir."""

import pytest
from fakes import FakeLLM, FakeRunner
from fastapi.testclient import TestClient

from infrapilot.graph.build import build_graph
from infrapilot.graph.checkpoint import open_checkpointer
from infrapilot.main import create_app

SLOTS = {"name": "payments-db", "environment": "staging", "team": "payments", "size": "small"}
NO_NAME = {k: v for k, v in SLOTS.items() if k != "name"}
REQUEST = "Postgres in staging for payments, small"


def client_for(tmp_path, llm, runner=None, db="cp.sqlite"):
    runner = runner or FakeRunner()
    graph = build_graph(llm, runner, 0.7, checkpointer=open_checkpointer(tmp_path / db))
    return TestClient(create_app(checks=[], graph_factory=lambda: graph)), runner


def test_create_pauses_for_approval_with_the_plan(tmp_path):
    client, _ = client_for(tmp_path, FakeLLM(SLOTS))
    r = client.post("/requests", json={"request": REQUEST})
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "needs_approval"
    assert body["resource_type"] == "postgres"
    assert body["resource"]["size"] == "small"
    assert body["plan"]["add"] == 1
    assert client.get(f"/requests/{body['id']}").json() == body


def test_approve_finishes_the_request(tmp_path):
    client, _ = client_for(tmp_path, FakeLLM(SLOTS))
    rid = client.post("/requests", json={"request": REQUEST}).json()["id"]
    body = client.post(f"/requests/{rid}/approve", json={"approved": True}).json()
    assert body["status"] == "done"
    assert body["approval"] == "approved"


def test_reject_finishes_the_request(tmp_path):
    client, _ = client_for(tmp_path, FakeLLM(SLOTS))
    rid = client.post("/requests", json={"request": REQUEST}).json()["id"]
    body = client.post(f"/requests/{rid}/approve", json={"approved": False}).json()
    assert body["approval"] == "rejected"


@pytest.mark.parametrize("value", ["yes", "true", 1, None])
def test_approve_needs_a_real_boolean(tmp_path, value):
    client, _ = client_for(tmp_path, FakeLLM(SLOTS))
    rid = client.post("/requests", json={"request": REQUEST}).json()["id"]
    r = client.post(f"/requests/{rid}/approve", json={"approved": value})
    assert r.status_code == 422
    assert client.get(f"/requests/{rid}").json()["status"] == "needs_approval"


def test_clarify_then_answer_then_approval(tmp_path):
    client, _ = client_for(tmp_path, FakeLLM([NO_NAME, SLOTS]))
    body = client.post("/requests", json={"request": REQUEST}).json()
    assert body["status"] == "needs_answer"
    assert "called" in body["question"]
    body = client.post(f"/requests/{body['id']}/answer", json={"answer": "payments-db"}).json()
    assert body["status"] == "needs_approval"


@pytest.mark.parametrize("answer", ["", "   "])
def test_blank_answer_is_refused(tmp_path, answer):
    client, _ = client_for(tmp_path, FakeLLM(NO_NAME))
    rid = client.post("/requests", json={"request": REQUEST}).json()["id"]
    assert client.post(f"/requests/{rid}/answer", json={"answer": answer}).status_code == 422


def test_policy_reject_is_done_with_violations(tmp_path):
    client, runner = client_for(tmp_path, FakeLLM({**SLOTS, "public": True}))
    body = client.post("/requests", json={"request": REQUEST + ", make it public"}).json()
    assert body["status"] == "done"
    assert body["outcome"] == "reject"
    assert [v["rule"] for v in body["violations"]] == ["no-public"]
    assert runner.calls == []


def test_unknown_id_is_404(tmp_path):
    client, _ = client_for(tmp_path, FakeLLM(SLOTS))
    assert client.get("/requests/nope").status_code == 404
    assert client.post("/requests/nope/approve", json={"approved": True}).status_code == 404


def test_wrong_step_is_409(tmp_path):
    client, _ = client_for(tmp_path, FakeLLM(SLOTS))
    rid = client.post("/requests", json={"request": REQUEST}).json()["id"]
    # Paused for approval, so an answer is the wrong move.
    assert client.post(f"/requests/{rid}/answer", json={"answer": "x"}).status_code == 409
    client.post(f"/requests/{rid}/approve", json={"approved": True})
    # Done: approving twice must not re-run anything.
    assert client.post(f"/requests/{rid}/approve", json={"approved": True}).status_code == 409


def test_approval_survives_an_api_restart(tmp_path):
    first, runner = client_for(tmp_path, FakeLLM(SLOTS))
    rid = first.post("/requests", json={"request": REQUEST}).json()["id"]
    # A new app and graph on the same SQLite file stands in for a restarted server.
    second, runner2 = client_for(tmp_path, FakeLLM(SLOTS))
    body = second.post(f"/requests/{rid}/approve", json={"approved": True}).json()
    assert body["approval"] == "approved"
    assert len(runner.calls) == 1 and runner2.calls == []


def test_extra_fields_are_refused(tmp_path):
    client, _ = client_for(tmp_path, FakeLLM(SLOTS))
    r = client.post("/requests", json={"request": REQUEST, "public": True})
    assert r.status_code == 422
