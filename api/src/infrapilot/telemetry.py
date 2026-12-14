"""OpenTelemetry setup and the few helpers the rest of the code uses (ADRs 032, 035).

One trace per request: the trace id *is* the request id (UUID without dashes), so the
UI can link a request to its trace without a lookup table. Every pause/resume of the
same request is a new root span in the same trace.

The provider is process-local and created by `configure()`. Span processors:
metrics (always, writes to SQLite) and an OTLP exporter only when configured. With no
endpoint nothing leaves the process.
"""

import base64
import contextlib
import contextvars
import functools
import json
import logging
import secrets
import time
import uuid
from collections.abc import Callable, Iterator
from typing import Any

from langgraph.errors import GraphInterrupt
from opentelemetry import trace
from opentelemetry.sdk.trace import SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter
from opentelemetry.trace import NonRecordingSpan, SpanContext, Status, StatusCode, TraceFlags

log = logging.getLogger("infrapilot.telemetry")

_provider: TracerProvider = TracerProvider()
TRACE_NAME = "infrapilot.request"


def tracer() -> trace.Tracer:
    return _provider.get_tracer("infrapilot")


def request_id_to_trace_id(request_id: str) -> int:
    try:
        return uuid.UUID(request_id).int
    except ValueError:  # non-UUID ids (tests): stable derived id
        return uuid.uuid5(uuid.NAMESPACE_OID, request_id).int


def trace_id_to_request_id(trace_id: int) -> str:
    return str(uuid.UUID(int=trace_id))


def current_trace_id_hex() -> str | None:
    ctx = trace.get_current_span().get_span_context()
    return format(ctx.trace_id, "032x") if ctx.is_valid else None


def build_exporter(
    endpoint: str | None,
    langfuse_host: str | None = None,
    public_key: str | None = None,
    secret_key: str | None = None,
) -> SpanExporter | None:
    """OTLP/HTTP exporter, or None when nothing is configured (no-op: no export)."""
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

    if endpoint:
        return OTLPSpanExporter(endpoint=endpoint, timeout=5)
    if langfuse_host and public_key and secret_key:
        token = base64.b64encode(f"{public_key}:{secret_key}".encode()).decode()
        return OTLPSpanExporter(
            endpoint=f"{langfuse_host.rstrip('/')}/api/public/otel/v1/traces",
            headers={"Authorization": f"Basic {token}"},
            timeout=5,
        )
    return None


def configure(
    processors: list[SpanProcessor] | None = None, exporter: SpanExporter | None = None
) -> TracerProvider:
    """Replace the process-wide provider. `exporter` is batched; `processors` as given."""
    global _provider
    provider = TracerProvider()
    for p in processors or []:
        provider.add_span_processor(p)
    if exporter is not None:
        provider.add_span_processor(BatchSpanProcessor(exporter))
    _provider = provider
    return provider


def add_exporter(exporter: SpanExporter) -> None:
    """Synchronous export, for tests (in-memory exporter)."""
    _provider.add_span_processor(SimpleSpanProcessor(exporter))


@contextlib.contextmanager
def request_span(request_id: str, name: str) -> Iterator[trace.Span]:
    """Root span of one API call, placed in the trace derived from the request id."""
    parent = trace.set_span_in_context(
        NonRecordingSpan(
            SpanContext(
                trace_id=request_id_to_trace_id(request_id),
                span_id=secrets.randbits(64) or 1,
                is_remote=True,
                trace_flags=TraceFlags(TraceFlags.SAMPLED),
            )
        )
    )
    with tracer().start_as_current_span(name, context=parent) as span:
        span.set_attribute("infrapilot.request_id", request_id)
        # Several root spans share one trace (create, stream, approve); without a fixed
        # name Langfuse labels the trace after whichever arrives first.
        span.set_attribute("langfuse.trace.name", TRACE_NAME)
        try:
            yield span
        except Exception as e:
            span.set_attribute("infrapilot.failure_reason", type(e).__name__)
            raise


def annotate_view(sp: trace.Span, view: Any) -> None:
    """Copy the outcome of a RequestView onto the request span (metrics read these)."""
    sp.set_attribute("infrapilot.status", view.status)
    if view.outcome:
        sp.set_attribute("infrapilot.outcome", str(getattr(view.outcome, "value", view.outcome)))
    if view.outcome in ("error", "reject") and view.reason:
        sp.set_attribute("infrapilot.failure_reason", f"{view.outcome}: {view.reason}"[:120])
    elif view.status == "failed":
        sp.set_attribute("infrapilot.failure_reason", "node_crashed")


@contextlib.contextmanager
def span(name: str, **attrs: Any) -> Iterator[trace.Span]:
    """Child span of whatever is current (terraform runs, classifier calls)."""
    with tracer().start_as_current_span(name) as s:
        for k, v in attrs.items():
            s.set_attribute(k, v)
        yield s


def instrument_node(name: str, fn: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap a graph node in a `node.<name>` span with a latency attribute and a log line.

    Interrupts are control flow, not errors: they are recorded as an attribute only.
    """

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        start = time.perf_counter()
        with tracer().start_as_current_span(
            f"node.{name}", record_exception=False, set_status_on_exception=False
        ) as s:
            s.set_attribute("infrapilot.node", name)
            try:
                result = fn(*args, **kwargs)
            except GraphInterrupt:
                s.set_attribute("infrapilot.interrupted", True)
                raise
            except Exception as e:
                s.set_status(Status(StatusCode.ERROR, type(e).__name__))
                s.set_attribute("infrapilot.failure_reason", type(e).__name__)
                raise
            finally:
                ms = (time.perf_counter() - start) * 1000
                s.set_attribute("infrapilot.duration_ms", ms)
                log.info("node finished", extra={"node": name, "duration_ms": round(ms, 2)})
        return result

    return wrapper


# --- LLM calls ---------------------------------------------------------------

_usage: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "llm_usage", default=None
)


def record_llm_usage(**usage: Any) -> None:
    """Called by the real client after a response: input_tokens, output_tokens,
    cost_usd, model, provider, fallback_attempt. The wrapper copies it onto the span."""
    _usage.set(usage)


def provider_of(model: str) -> str:
    return model.split("/", 1)[0] if "/" in model else "unknown"


class TracedLLM:
    """Wraps any LLMClient: one `llm.complete` span per call. Never records prompts."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.model = getattr(inner, "model", type(inner).__name__)

    def complete_json(self, **kwargs: Any) -> dict[str, Any]:
        _usage.set(None)
        start = time.perf_counter()
        with tracer().start_as_current_span("llm.complete") as s:
            s.set_attribute("infrapilot.llm", True)
            s.set_attribute("infrapilot.schema", kwargs.get("schema_name", ""))
            try:
                return self.inner.complete_json(**kwargs)
            except Exception as e:
                s.set_status(Status(StatusCode.ERROR, type(e).__name__))
                s.set_attribute("infrapilot.failure_reason", f"llm:{type(e).__name__}")
                raise
            finally:
                u = _usage.get() or {}
                model = u.get("model", self.model)
                cost = u.get("cost_usd")
                s.set_attribute("gen_ai.request.model", model)
                s.set_attribute("gen_ai.system", u.get("provider", provider_of(model)))
                s.set_attribute("gen_ai.usage.input_tokens", int(u.get("input_tokens") or 0))
                s.set_attribute("gen_ai.usage.output_tokens", int(u.get("output_tokens") or 0))
                s.set_attribute("infrapilot.cost_usd", float(cost or 0.0))
                s.set_attribute("infrapilot.fallback_attempt", int(u.get("fallback_attempt", 0)))
                s.set_attribute("infrapilot.duration_ms", (time.perf_counter() - start) * 1000)
                if cost is not None:  # Langfuse reads this to show cost
                    s.set_attribute(
                        "langfuse.observation.cost_details", json.dumps({"total": cost})
                    )
