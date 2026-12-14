"""Tracing, JSON logs and /metrics, all offline with fakes and in-memory exporters."""

import contextlib
import io
import json
import logging
import uuid
from types import SimpleNamespace

from fakes import FakeLLM, FakeRunner
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from infrapilot import telemetry
from infrapilot.graph.build import build_graph
from infrapilot.graph.checkpoint import open_checkpointer
from infrapilot.logging_setup import JsonFormatter
from infrapilot.main import create_app
from infrapilot.metrics import MetricsStore, percentile
from infrapilot.terraform import TerraformError

SLOTS = {"name": "payments-db", "environment": "staging", "team": "payments", "size": "small"}
REQUEST = "Postgres in staging for payments, small"


class UsageLLM(FakeLLM):
    """FakeLLM that reports token usage the way LiteLLMClient does."""

    model = "gemini/test-model"

    def complete_json(self, **kw):
        out = super().complete_json(**kw)
        telemetry.record_llm_usage(
            model=self.model,
            provider="gemini",
            input_tokens=120,
            output_tokens=30,
            cost_usd=0.0004,
            fallback_attempt=1,
        )
        return out


def make_client(tmp_path, llm=None, runner=None):
    store = MetricsStore(tmp_path / "m.sqlite")
    graph = build_graph(
        llm or UsageLLM(SLOTS),
        runner or FakeRunner(),
        0.7,
        checkpointer=open_checkpointer(tmp_path / "cp.sqlite"),
    )
    client = TestClient(
        create_app(checks=[], graph_factory=lambda: graph, metrics_store=store),
        raise_server_exceptions=False,
    )
    spans = InMemorySpanExporter()
    telemetry.add_exporter(spans)
    return client, store, spans


def test_one_trace_per_request_with_node_and_llm_spans(tmp_path):
    client, _, spans = make_client(tmp_path)
    body = client.post("/requests", json={"request": REQUEST}).json()

    finished = spans.get_finished_spans()
    assert {format(s.context.trace_id, "032x") for s in finished} == {body["trace_id"]}
    assert body["trace_id"] == uuid.UUID(body["id"]).hex

    by_name = {s.name: s for s in finished}
    assert [n for n in by_name if n.startswith("node.")] == [
        "node.classify",
        "node.extract_slots",
        "node.validate",
        "node.policy_check",
        "node.render_tfvars",
        "node.terraform_plan",
        "node.summarise",
        "node.await_approval",
    ]
    root = by_name["request.create"]
    assert root.parent is not None and root.parent.is_remote  # trace id injected, no real parent
    assert all(s.parent is not None for s in finished)
    # LLM span is a child of the extract_slots node span.
    llm = next(
        s
        for s in finished
        if s.name == "llm.complete"
        and s.parent.span_id == by_name["node.extract_slots"].context.span_id
    )
    a = llm.attributes
    assert a["gen_ai.request.model"] == "gemini/test-model"
    assert a["gen_ai.system"] == "gemini"
    assert (a["gen_ai.usage.input_tokens"], a["gen_ai.usage.output_tokens"]) == (120, 30)
    assert a["infrapilot.cost_usd"] == 0.0004
    assert a["infrapilot.fallback_attempt"] == 1
    assert a["infrapilot.duration_ms"] >= 0
    assert "payments" not in json.dumps({k: str(v) for k, v in a.items()})  # no prompt content


def test_resume_stays_in_the_same_trace(tmp_path):
    client, _, spans = make_client(tmp_path)
    body = client.post("/requests", json={"request": REQUEST}).json()
    client.post(f"/requests/{body['id']}/approve", json={"approved": True})
    traces = {format(s.context.trace_id, "032x") for s in spans.get_finished_spans()}
    assert traces == {body["trace_id"]}
    names = [s.name for s in spans.get_finished_spans()]
    assert "request.needs_approval" in names


def test_interrupt_is_not_an_error_span(tmp_path):
    client, _, spans = make_client(tmp_path)
    client.post("/requests", json={"request": REQUEST})
    approval = next(s for s in spans.get_finished_spans() if s.name == "node.await_approval")
    assert approval.attributes["infrapilot.interrupted"] is True
    assert approval.status.status_code.name != "ERROR"


def test_terraform_runs_get_spans(tmp_path):
    from infrapilot.terraform import TerraformRunner

    _, _, spans = make_client(tmp_path)
    runner = TerraformRunner(terraform_bin="definitely-not-installed")
    with contextlib.suppress(TerraformError):
        runner._run(["init"], tmp_path)
    assert "terraform.init" in [s.name for s in spans.get_finished_spans()]


def test_log_line_inside_a_node_carries_the_trace_id():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger("infrapilot")
    logger = logging.getLogger("infrapilot.test")
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    try:
        rid = str(uuid.uuid4())

        def node(state):
            logger.info("inside node", extra={"resource": "postgres"})
            return {}

        with telemetry.request_span(rid, "request.create"):
            telemetry.instrument_node("demo", node)({})
        logger.info("outside")
    finally:
        root.removeHandler(handler)
    lines = [json.loads(line) for line in stream.getvalue().splitlines()]
    inside, finished, outside = lines
    assert inside["trace_id"] == uuid.UUID(rid).hex
    assert inside["span_id"] and inside["resource"] == "postgres"
    assert finished["message"] == "node finished" and finished["node"] == "demo"
    assert finished["trace_id"] == inside["trace_id"]
    assert outside["trace_id"] is None


def test_metrics_endpoint_aggregates_requests(tmp_path):
    client, _, _ = make_client(tmp_path)
    rid = client.post("/requests", json={"request": REQUEST}).json()["id"]
    client.post(f"/requests/{rid}/approve", json={"approved": True})
    client.post("/requests", json={"request": REQUEST})

    m = client.get("/metrics").json()
    assert m["total_requests"] == 2
    assert sum(d["count"] for d in m["requests_per_day"]) == 2
    assert m["outcome_mix"] == {"plan": 1, "error": 1}  # postgres apply is refused (M3)
    assert {"classify", "extract_slots", "terraform_plan"} <= set(m["node_latency_ms"])
    assert m["node_latency_ms"]["classify"]["count"] == 2
    assert m["node_latency_ms"]["classify"]["p95"] >= m["node_latency_ms"]["classify"]["p50"]
    assert m["cost"]["llm_calls"] == 4  # extract_slots + summarise per request
    assert m["cost"]["total_usd"] == 0.0016
    assert m["cost"]["per_request_usd"] == 0.0008
    assert m["cost"]["by_model"][0]["model"] == "gemini/test-model"
    assert [r["count"] for r in m["top_failure_reasons"]] == [1]  # the refused apply


def test_metrics_record_failure_reasons(tmp_path):
    runner = FakeRunner(error=TerraformError("boom"))
    client, _, _ = make_client(tmp_path, runner=runner)
    client.post("/requests", json={"request": REQUEST})
    client.post("/requests", json={"request": REQUEST})
    m = client.get("/metrics").json()
    assert m["top_failure_reasons"][0]["count"] == 2
    assert "TerraformError" in m["top_failure_reasons"][0]["reason"] or (
        m["top_failure_reasons"][0]["reason"].startswith("error")
    )


def test_metrics_empty_store(tmp_path):
    client, _, _ = make_client(tmp_path)
    m = client.get("/metrics").json()
    assert m["total_requests"] == 0 and m["cost"]["per_request_usd"] == 0.0


def test_percentile_nearest_rank():
    assert percentile([], 95) == 0.0
    assert percentile([1, 2, 3, 4], 50) == 2
    assert percentile(list(range(1, 101)), 95) == 95


def test_exporter_is_none_without_config_and_built_with_keys():
    assert telemetry.build_exporter(None) is None
    exp = telemetry.build_exporter(None, "http://lf:3000/", "pk", "sk")
    assert exp._endpoint == "http://lf:3000/api/public/otel/v1/traces"
    assert exp._client._headers["authorization"].startswith("Basic ")
    assert telemetry.build_exporter("http://x/v1/traces")._endpoint == "http://x/v1/traces"


def test_litellm_client_reports_usage(monkeypatch):
    import litellm

    from infrapilot.llm import LiteLLMClient

    resp = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"a": 1}'))],
        usage=SimpleNamespace(prompt_tokens=7, completion_tokens=3),
    )
    monkeypatch.setattr(litellm, "completion", lambda **kw: resp)
    monkeypatch.setattr(litellm, "completion_cost", lambda **kw: 0.001)
    llm = telemetry.TracedLLM(LiteLLMClient("gemini/x", 5))
    exporter = InMemorySpanExporter()
    telemetry.configure()
    telemetry.add_exporter(exporter)
    assert llm.complete_json(system="s", user="u", schema={}, schema_name="n") == {"a": 1}
    a = exporter.get_finished_spans()[0].attributes
    assert a["gen_ai.usage.input_tokens"] == 7
    assert a["infrapilot.cost_usd"] == 0.001
    assert a["gen_ai.system"] == "gemini"


def test_trace_has_a_fixed_name_and_a_classifier_span(tmp_path):
    client, _, spans = make_client(tmp_path)
    body = client.post("/requests", json={"request": REQUEST}).json()
    client.post(f"/requests/{body['id']}/approve", json={"approved": True})
    finished = spans.get_finished_spans()

    roots = [s for s in finished if s.name.startswith("request.")]
    assert len(roots) >= 2
    assert {s.attributes["langfuse.trace.name"] for s in roots} == {telemetry.TRACE_NAME}

    node = next(s for s in finished if s.name == "node.classify")
    clf = next(s for s in finished if s.name == "classifier.predict")
    assert clf.parent.span_id == node.context.span_id
    assert clf.attributes["infrapilot.classifier"] == "keyword"
    assert clf.attributes["infrapilot.intent_label"] == "postgres"
    assert clf.attributes["infrapilot.intent_confidence"] == 0.9


def test_model_classifier_gets_its_own_span(tmp_path):
    from infrapilot.graph.classify import make_classify

    class FakeIntent:
        def predict(self, text):
            return "postgres", 0.97

    spans = InMemorySpanExporter()
    telemetry.add_exporter(spans)
    out = make_classify(FakeIntent())({"request": REQUEST})
    assert out["confidence"] == 0.97
    clf = next(s for s in spans.get_finished_spans() if s.name == "classifier.predict")
    assert clf.attributes["infrapilot.classifier"] == "onnx"
    assert clf.attributes["infrapilot.intent_label"] == "postgres"
