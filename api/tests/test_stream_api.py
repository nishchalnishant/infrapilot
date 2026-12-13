"""SSE, cancel and history endpoints, using the same fakes as test_requests_api."""

import json
import threading
from pathlib import Path

from fakes import FakeLLM
from test_requests_api import NO_NAME, REQUEST, SLOTS, client_for

from infrapilot import stream_api

S3 = {"name": "logs-bucket", "environment": "staging", "team": "payments"}


def events(response) -> list[tuple[str, dict]]:
    out = []
    for block in response.text.strip().split("\n\n"):
        name, data = block.split("\n")
        out.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return out


def names(evs):
    return [n for n, _ in evs]


def test_stream_emits_steps_then_plan_ready(tmp_path):
    client, _ = client_for(tmp_path, FakeLLM(SLOTS))
    r = client.post("/requests/stream", json={"request": REQUEST})
    assert r.headers["content-type"].startswith("text/event-stream")
    evs = events(r)
    assert names(evs)[-1] == "plan_ready"
    started = [e["node"] for n, e in evs if n == "node_started"]
    assert started[:2] == ["classify", "extract_slots"]
    assert "summarise" in started
    assert all(e["id"] == evs[-1][1]["id"] for _, e in evs)
    last = evs[-1][1]
    assert last["status"] == "needs_approval"
    assert last["summary"] and last["plan"]["add"] == 1


def test_stream_clarify_answer_approve_flow(tmp_path):
    client, _ = client_for(tmp_path, FakeLLM([NO_NAME, SLOTS]))
    evs = events(client.post("/requests/stream", json={"request": REQUEST}))
    assert names(evs)[-1] == "question"
    rid = evs[-1][1]["id"]
    evs = events(client.post(f"/requests/{rid}/answer/stream", json={"answer": "payments-db"}))
    assert names(evs)[-1] == "plan_ready"
    evs = events(client.post(f"/requests/{rid}/approve/stream", json={"approved": False}))
    assert names(evs)[-1] == "done"
    assert evs[-1][1]["approval"] == "rejected"


def test_stream_s3_approve_applies(tmp_path):
    client, runner = client_for(tmp_path, FakeLLM(S3))
    evs = events(client.post("/requests/stream", json={"request": "s3 bucket for logs"}))
    rid = evs[-1][1]["id"]
    evs = events(client.post(f"/requests/{rid}/approve/stream", json={"approved": True}))
    assert evs[-1][1]["outcome"] == "applied"
    assert len(runner.apply_calls) == 1


def test_stream_wrong_state_is_409_and_unknown_is_404(tmp_path):
    client, _ = client_for(tmp_path, FakeLLM(SLOTS))
    rid = events(client.post("/requests/stream", json={"request": REQUEST}))[-1][1]["id"]
    assert client.post(f"/requests/{rid}/answer/stream", json={"answer": "x"}).status_code == 409
    r = client.post("/requests/nope/approve/stream", json={"approved": True})
    assert r.status_code == 404


def test_stream_error_is_generic(tmp_path):
    class Boom(FakeLLM):
        def complete_json(self, *a, **k):
            raise RuntimeError("secret-internal-detail")

    client, _ = client_for(tmp_path, Boom(SLOTS))
    r = client.post("/requests/stream", json={"request": REQUEST})
    evs = events(r)
    assert "secret-internal-detail" not in r.text
    assert names(evs)[-1] in {"error", "question", "done"}


def test_cancel_paused_for_approval(tmp_path):
    client, _ = client_for(tmp_path, FakeLLM(SLOTS))
    rid = events(client.post("/requests/stream", json={"request": REQUEST}))[-1][1]["id"]
    body = client.post(f"/requests/{rid}/cancel").json()
    assert body["status"] == "done" and body["outcome"] == "cancelled"
    assert client.post(f"/requests/{rid}/cancel").status_code == 409


def test_cancel_paused_for_answer(tmp_path):
    client, _ = client_for(tmp_path, FakeLLM(NO_NAME))
    rid = events(client.post("/requests/stream", json={"request": REQUEST}))[-1][1]["id"]
    body = client.post(f"/requests/{rid}/cancel").json()
    assert body["outcome"] == "cancelled"


def test_cancel_removes_the_workdir(tmp_path):
    client, runner = client_for(tmp_path, FakeLLM(SLOTS))
    rid = events(client.post("/requests/stream", json={"request": REQUEST}))[-1][1]["id"]
    workdir = Path(runner.calls[0]["workdir"])
    assert workdir.exists()
    client.post(f"/requests/{rid}/cancel")
    assert not workdir.exists()


def test_cancel_unknown_is_404(tmp_path):
    client, _ = client_for(tmp_path, FakeLLM(SLOTS))
    assert client.post("/requests/nope/cancel").status_code == 404


def test_cancel_flag_stops_a_running_stream(tmp_path, monkeypatch):
    client, runner = client_for(tmp_path, FakeLLM(SLOTS))
    flag = threading.Event()
    flag.set()
    stream_api._active["fixed-id"] = flag  # as if POST /cancel arrived first
    monkeypatch.setattr(stream_api.uuid, "uuid4", lambda: "fixed-id")
    evs = events(client.post("/requests/stream", json={"request": REQUEST}))
    assert names(evs) == ["done"]
    assert evs[0][1]["outcome"] == "cancelled"
    assert runner.calls == []  # no node ran
    assert "fixed-id" not in stream_api._active


def test_history_lists_newest_first_with_status(tmp_path):
    client, _ = client_for(tmp_path, FakeLLM([SLOTS, SLOTS]))
    a = events(client.post("/requests/stream", json={"request": REQUEST}))[-1][1]["id"]
    b = client.post("/requests", json={"request": REQUEST + " again"}).json()["id"]
    rows = client.get("/requests").json()
    assert [r["id"] for r in rows][:2] == [b, a]
    assert rows[0]["request"] == REQUEST + " again" and rows[0]["status"] == "needs_approval"


def test_history_empty(tmp_path):
    client, _ = client_for(tmp_path, FakeLLM(SLOTS))
    assert client.get("/requests").json() == []
