# Milestones

## 1. Skeleton ✅

**Built**
- Repo layout (ADR 001), `Makefile` as the single entry point (`make help`).
- FastAPI app with `/health` (liveness) and `/ready` (readiness: LocalStack + Terraform binary), settings from env, 7 unit tests (ADR 002).
- Postgres Terraform module with validated variables, size-to-instance mapping, fixed safety settings and required tags; a LocalStack-pointed root stack (ADRs 003, 004).
- Integration test that copies `infra/` to a temp dir, plans postgres, and asserts on `terraform show -json`. This is the seed of the milestone 2 `terraform_plan` node.
- Next.js page that shows API readiness (ADR 006).
- Docker Compose for LocalStack, API and UI; Langfuse via its upstream compose (ADR 005).
- GitHub Actions: API, Terraform, UI and Compose jobs (ADR 007).

**Learning check (answer these before starting milestone 2)**
1. What's the difference between `/health` and `/ready`, and what breaks if an orchestrator's liveness probe hits `/ready`?
2. Why does `terraform plan` for the postgres stack work with no LocalStack running? Name one change to the module that would break that.
3. `publicly_accessible = false` is hard-coded in the module, and policy_check will also block public databases. Why have both? What's the cost of the duplication?
4. Why read the plan with `terraform show -json` instead of parsing `terraform plan` stdout? What's in `resource_changes[].change.actions` for a replace?
5. The integration test copies all of `infra/` into a temp dir before planning. What concurrency and security problems does that prevent once many users submit requests at once, and what does it not protect against?

## 2. Graph without ML (next)

Before starting: Claude explains the plan and waits for a go-ahead. Expected pieces: resource-type Pydantic models, a keyword stub classifier, slot extraction with structured output, validation, policy rules, tfvars renderer, a `terraform_plan` node built from the integration test, an approval interrupt with SQLite checkpoints, and unit tests per node.

## 6. Observability (done, built ahead of M3-M5)

**Built**
- OpenTelemetry tracing: trace id = request id, a span per graph node (wrapped in `build.py`), per LLM call (model, provider, tokens, cost from litellm, latency, fallback attempt) and per terraform init/plan/apply. OTLP/HTTP to Langfuse or any endpoint; no-op without config (ADRs 032, 035).
- JSON logs with `trace_id`/`span_id` on every line (ADR 034).
- SQLite metrics store fed by a span processor; `GET /metrics` (requests per day, outcome mix, node p50/p95, cost, top failures) (ADR 033).
- `ui/app/metrics/page.tsx` showing those numbers.

**Limits**
- Real Langfuse export and its attribute mapping are untested (no instance or keys here).
- No classifier span yet (`telemetry.span` is ready for M4); `fallback_attempt` stays 0 until M7 reports it.
- Metrics store is single-process SQLite; no retention or rollups.

**Learning check**
1. Why is an interrupt for human approval not recorded as an error span?
2. How can the UI link a request to its trace without storing the trace id anywhere?
3. Why are metrics derived from spans instead of instrumented separately? What can go wrong?
4. Why log only the exception type and never the prompt? What do you lose, and where do you get it back?
5. A resumed request produces several root spans in one trace. What are the trade-offs against one long span, and how would per-node p95 be wrong if retries re-ran a node?
