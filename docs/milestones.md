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

## 2. Graph without ML ✅ (agent-assisted; questions in docs/interview-prep.md)

Before starting: Claude explains the plan and waits for a go-ahead. Expected pieces: resource-type Pydantic models, a keyword stub classifier, slot extraction with structured output, validation, policy rules, tfvars renderer, a `terraform_plan` node built from the integration test, an approval interrupt with SQLite checkpoints, and unit tests per node.

## 6. Observability (done, built ahead of M3-M5)

**Built**
- OpenTelemetry tracing: trace id = request id, a span per graph node (wrapped in `build.py`), per LLM call (model, provider, tokens, cost from litellm, latency, fallback attempt) and per terraform init/plan/apply. OTLP/HTTP to Langfuse or any endpoint; no-op without config (ADRs 032, 035).
- JSON logs with `trace_id`/`span_id` on every line (ADR 034).
- SQLite metrics store fed by a span processor; `GET /metrics` (requests per day, outcome mix, node p50/p95, cost, top failures) (ADR 033).
- `ui/app/metrics/page.tsx` showing those numbers.

**Limits**
- Langfuse export verified by hand on 2026-12-13: `request.create` root, one span per node, `llm.complete` generation with model, tokens and cost. No classifier span; trace name empty.
- No classifier span yet (`telemetry.span` is ready for M4).
- Metrics store is single-process SQLite; no retention or rollups.

**Learning check**
1. Why is an interrupt for human approval not recorded as an error span?
2. How can the UI link a request to its trace without storing the trace id anywhere?
3. Why are metrics derived from spans instead of instrumented separately? What can go wrong?
4. Why log only the exception type and never the prompt? What do you lose, and where do you get it back?
5. A resumed request produces several root spans in one trace. What are the trade-offs against one long span, and how would per-node p95 be wrong if retries re-ran a node?

## 3. UI ✅ (agent-written, Nis to review)

Built: `summarise` node (static price table in `pricing.py`, LLM writes only the prose, deterministic fallback), `apply` node (LocalStack-only guard, saved plan.bin, s3_bucket only) plus `cleanup`, SSE endpoints (`stream_api.py`: node_started, node_finished, question, plan_ready, done, error), cancel, `GET /requests` history, and a Next.js UI (chat with live steps, clarify form, plan viewer with Approve/Reject, history, sanitised markdown, `useEventStream` hook with abort). One Playwright test mocks the API (`make test-e2e`). ADRs 016-019.

Known limits: apply is only covered with fakes (no real LocalStack run); the SSE hook and client are agent-written and unreviewed; the UI types mirror the API by hand.

Questions for Nis:
1. Why does the cost come from a static table and not the LLM, and what does the summary LLM see?
2. `apply` refuses non-LocalStack endpoints. Where is the guard enforced, and why also in code rather than only in config?
3. Why POST + fetch streaming instead of `EventSource`? How does the abort reach the server, and why is `POST /cancel` still needed?
4. A client disconnects mid-run. What state is the thread left in, and how does `update_state(as_node="cleanup")` make that durable?
5. Why is `react-markdown` without `rehype-raw` enough against injected HTML in an LLM summary? What would still be unsafe (links, images)?

## 5. Evals (built in parallel; agent-written, Nis to review)

**Built**
- `evals/cases.jsonl`: 202 labelled cases (generator `evals/build_cases.py`), tags per CLAUDE.md section 6 (ADR 027).
- `python -m infrapilot.evals.run` / `make eval`: offline replay mode (CI, no key) and live mode (needs a key). Writes `evals/results/latest.{json,md}` (ADR 024).
- `evals/thresholds.json` gate, run in the CI `api` job (ADR 025). Policy-violation catch rate must be 1.0.
- `evals/judge.py` + `evals/judge_labels.jsonl` (30 labels): `make eval-judge` reports accuracy and Cohen's kappa (ADR 026). The judge prompt is an agent draft of an [I write it] part.
- 17 unit tests in `api/tests/test_evals.py`.

**Offline baseline (keyword stub classifier, 2026-12-13)**
202 cases: intent accuracy 0.9455, field exact match 0.9739, correct-outcome 0.9455, policy catch 1.0, clarification rate 0.2129, p50 1.7 ms, p95 3.5 ms, cost 0. The 11 misses are intentional stub gaps (paraphrases without keywords, unsupported actions on databases, keyword-less ambiguous requests) for M4 to fix.

**Learning check**
1. Offline mode replays the recorded extraction. What does that let you test, and what can it never tell you about the extractor?
2. Why must policy-violation catch rate be exactly 1.0 while intent accuracy only needs a margin? What would you do if one injection case slipped through?
3. Cohen's kappa vs accuracy: with 27 faithful and 3 unfaithful labels, a judge that always says "faithful" scores 90% accuracy. What is its kappa, and why does that matter?
4. The suite keeps 11 cases that currently fail. Argue for and against that, and say when you would raise the thresholds.
5. Live-mode gate failures don't change the exit code. Why, and what would you add to still catch a real regression there?

## 7. Reliability ✅
Built: ordered model fallback with per-model timeout and full-jitter retries (transient errors only); Terraform `init` retry and process-group kill on timeout; per-request lock around approve/answer; 503/504/502 error mapping; `failed` status with `/retry`; chaos test where provider 1 dies mid-run. ADRs 028-031.

Interview questions (easy to hard):
1. Which errors do we retry and which do we not, and why is a 400 not retried but still triggers fallback?
2. What is full jitter, and why is it better than a fixed or plain exponential delay?
3. Why do we set litellm's `num_retries=0` and retry ourselves? What breaks otherwise?
4. Two approvals arrive at once. How does the code ensure `apply` runs once, and why does that fail with two uvicorn workers? What would you use instead?
5. A node crashes after its checkpoint. What does LangGraph store, how does `/retry` continue without re-running earlier nodes, and why is retrying `apply` automatically dangerous?


## 4. Intent classifier (done, agent-written; review it)

- Dataset: 1,030 requests (320 hand-written-style seeds + templates), 80/20 stratified split (ADR 022).
- DistilBERT fine-tune with class weights on MPS in 45 s; test accuracy 0.985, macro F1 0.986 (ADR 021).
- ONNX export, onnxruntime + tokenizers in the API behind a Protocol with keyword fallback; p50 53 ms CPU (ADR 020, 023).
- Independent eval (`make eval-model`): intent accuracy 0.906 vs keyword 0.9455; correct outcome 0.955 vs 0.9455.
- LLM-only baseline (Gemini Flash Lite, 2026-12-13): acc 0.929, macro F1 0.929, p50 769 ms, p95 916 ms, $0.21 per 1k. Pending: LLM-generated data.

**Learning check (answer before milestone 5 work continues)**
1. Why class weights `N/(K*n_c)` rather than oversampling, and what would macro F1 vs accuracy tell you if `unsupported` were 60% of the data?
2. The test accuracy is 98.5% but the eval suite shows intent accuracy of 90.6%. Name two reasons for the gap and one fix.
3. Why is `torch.onnx.export` followed by an ONNX-vs-torch logit check, and what went wrong when the reference logits were computed after export?
4. The model predicts `redis` but only postgres and s3_bucket have modules. Why reject with a specific reason rather than treat it as `unsupported`, and what changes when a redis module is added?
5. Compare fine-tuned DistilBERT with a few-shot LLM classifier on accuracy, p95 latency, cost per 1k and failure modes. When would you pick the LLM anyway?

### M4 follow-up (2026-12-13)
Added the `ambiguous` label plus unsupported engine/action seeds, retrained. Test split acc 0.988 / macro F1 0.990; `make eval-model` intent accuracy 0.906 -> 0.970 (stub 0.9455), correct-outcome 0.955 -> 0.980. Extra question for Nis: why is an explicit `ambiguous` class more reliable than a softmax-confidence threshold for triggering a clarifying question?

## 8. Polish ✅

**Built**
- README rewritten per CLAUDE.md section 11: Mermaid architecture, ADR index with reasons, classifier and eval tables from the repo's own results files, known limits, next steps. The demo GIF is a marked TODO (`docs/demo.gif` does not exist).
- CI `e2e` job runs the Playwright test with a cached browser install (ADR 036).
- UI retry button for `failed` requests (calls `POST /requests/{id}/retry`), covered by a second Playwright test.
- `docs/interview-prep.md`: all milestone questions with model answers, plus the list of agent-written [I write it] parts to review.

**Pending a key or a manual step**
- Live LLM eval on a schedule (one manual run recorded: see the 2026-12-13 entry below).
- Record the demo GIF.
- Nis's reviews: `policy.py`, judge prompt, `ml/train.py`, `ui/lib/useEventStream.ts`; answers to the learning checks.

## Live runs (2026-12-13, ADR 037)

- LLM-only baseline, judge validation (30 labels: accuracy 0.967, kappa 0.933) and the first live eval run with a Gemini key.
- First live eval: field match 0.719, correct outcome 0.802, 50 mismatches. Causes: Gemini structured output dropped the `tags` dict (`patternProperties`), team names not normalised, six eval labels expected an unstated size.
- Fixes: tags as `{key, value}` pairs converted in code, `normalise_team`, prompt rule to record injection asks for policy to judge, sized policy cases, `evals/thresholds.live.json`, Makefile loads `.env`.
- Final live eval: intent 0.9455, field 0.961, outcome 0.941, policy catch 1.0, clarification 0.218, p95 2.04 s, $0.00024 per request, 13 mismatches (11 classifier misses).
- Live eval with the fine-tuned DistilBERT (`make eval-live-model`, after ADR 038): intent 0.970, field 0.980, outcome 0.970, policy catch 1.0, p95 1.90 s, 8 mismatches (6 classifier errors).
- Question for Nis: the offline replay passed while live field match was 0.72. What does the replay actually test, and what would you change so a schema bug like the tags one shows up in CI without a key?
