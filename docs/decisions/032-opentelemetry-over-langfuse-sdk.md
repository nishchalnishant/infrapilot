# 032. OpenTelemetry as the instrumentation layer, Langfuse as one backend

**Status:** accepted (milestone 6)

## Context
We need one trace per request across graph nodes, LLM calls and Terraform runs, shown in Langfuse. No API keys or Langfuse instance exist in dev or CI, so tracing must work and be testable offline.

## Decision
Instrument with the OpenTelemetry SDK (`telemetry.py`). Export OTLP/HTTP to `INFRAPILOT_OTEL_ENDPOINT`, or to Langfuse's `/api/public/otel/v1/traces` when Langfuse host and keys are set (Basic auth). With neither, spans are created but not exported. Tests attach `InMemorySpanExporter`. LLM spans use `gen_ai.*` attributes plus `langfuse.observation.cost_details`; prompts and completions are never recorded.

## Alternatives
- **Langfuse Python SDK / `@observe`**: nicer LLM views out of the box, but ties every node to one vendor, needs a server to test against, and isn't useful for Terraform or HTTP spans.
- **litellm's Langfuse callback**: covers LLM calls only; no node or Terraform spans.

## Consequences
- Swapping backend (Tempo, Jaeger) is an env var change.
- Langfuse renders generic spans well but LLM-specific UI depends on attribute mapping, which is untested against a live server.
- The SDK adds two dependencies (`opentelemetry-sdk`, OTLP HTTP exporter).
