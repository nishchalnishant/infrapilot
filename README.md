# InfraPilot

Platform teams spend hours turning "I need a small Postgres in staging for payments" into correct, policy-compliant Terraform. InfraPilot is an agent that does that translation, shows the plan, cost estimate and policy warnings, and waits for a human to approve before anything is applied (to LocalStack only).

![demo](docs/demo.gif)

> TODO: record `docs/demo.gif` (3 minutes: request, clarify, plan viewer, approve, metrics page). The file does not exist yet.

The LLM never writes Terraform. It only fills typed, validated fields; policy runs in plain Python after the LLM, so prompt injection cannot bypass it.

## Architecture

```mermaid
flowchart LR
  UI["Next.js UI<br/>chat, plan viewer, history, metrics"] -- "POST + fetch, SSE events" --> API["FastAPI"]
  API --> G
  subgraph G["LangGraph workflow (SQLite checkpoints)"]
    direction LR
    classify --> extract_slots --> clarify
    clarify -.->|answer| classify
    extract_slots --> validate --> policy_check --> render_tfvars --> terraform_plan --> summarise --> await_approval --> apply --> cleanup
  end
  classify --- ONNX["DistilBERT ONNX classifier<br/>(keyword fallback)"]
  extract_slots --- LLM["LiteLLM<br/>ordered fallback, jittered retries"]
  summarise --- LLM
  terraform_plan --- TF["Terraform runner<br/>per-request workdir"]
  apply --- TF
  TF --> LS["LocalStack (s3_bucket apply only)"]
  G -. "OTel spans" .-> LF["Langfuse"]
  G -. "span processor" .-> M[("SQLite metrics")]
  M --> API
```

Request id = LangGraph thread id = trace id, so a request, its checkpoint and its trace are linked without extra storage.

## Run it locally

Prerequisites: Docker, [uv](https://docs.astral.sh/uv/), Node 22, Terraform 1.6+, and a free LocalStack auth token ([why](docs/decisions/003-localstack-explicit-endpoints.md)).

```bash
cp .env.example .env          # add LOCALSTACK_AUTH_TOKEN
make up                       # LocalStack + API + UI
open http://localhost:3001
```

Without Docker or keys (plans run offline; LLM steps need a provider key, e.g. `GEMINI_API_KEY`):

```bash
make install
make test                     # unit tests, no Terraform or keys needed
make eval                     # 202-case eval, offline replay, threshold gate
make test-e2e                 # Playwright approve + retry flow (API mocked)
make dev-api                  # :8000
make dev-ui                   # :3001
make langfuse-up              # optional, Langfuse on :3000 (LANGFUSE_INIT_* in .env pre-creates the project and keys)
```

## Design decisions

| # | Why |
|---|---|
| [001](docs/decisions/001-monorepo-layout.md) | One repo split by deployable, so CI and Docker contexts stay small |
| [002](docs/decisions/002-python-uv-fastapi-pydantic.md) | Python 3.12, uv, FastAPI, Pydantic v2: typed end to end, fast installs |
| [003](docs/decisions/003-localstack-explicit-endpoints.md) | Explicit provider endpoints so Terraform can never reach a real account |
| [004](docs/decisions/004-terraform-modules-and-offline-plans.md) | Modules plus per-resource stacks; plans need no running LocalStack |
| [005](docs/decisions/005-langfuse-upstream-compose.md) | Langfuse from its upstream compose file instead of a hand-maintained copy |
| [006](docs/decisions/006-nextjs-app-router.md) | Next.js App Router with Tailwind |
| [007](docs/decisions/007-ci-pipeline.md) | Four parallel CI jobs on every push |
| [008](docs/decisions/008-typed-resource-models.md) | Typed models are the contract between the LLM and Terraform |
| [009](docs/decisions/009-langgraph-workflow.md) | LangGraph gives interrupts and checkpoints for human-in-the-loop |
| [010](docs/decisions/010-litellm-structured-output.md) | JSON-schema structured output for slot extraction, one API for many providers |
| [011](docs/decisions/011-llm-client-protocol-and-fakes.md) | `LLMClient` protocol so tests use a fake, not the network |
| [012](docs/decisions/012-policy-as-python.md) | Policy rules in plain Python after the LLM; OPA deferred |
| [013](docs/decisions/013-terraform-runner-workdirs.md) | Per-request workdir and saved plan file isolate concurrent requests |
| [014](docs/decisions/014-interrupts-and-sqlite-checkpoints.md) | Interrupts plus SQLite checkpoints make approvals survive restarts |
| [015](docs/decisions/015-request-api-shape.md) | Thread id as request id; one view for every step |
| [016](docs/decisions/016-summarise-and-apply.md) | Cost from a static price table; apply only the saved plan, LocalStack only |
| [017](docs/decisions/017-sse-cancel-history.md) | SSE events, explicit cancel and history endpoints |
| [018](docs/decisions/018-ui-structure-markdown-and-sse-hook.md) | Sanitised markdown (no raw HTML) and a POST-based SSE hook |
| [019](docs/decisions/019-playwright-mocks-the-api.md) | Playwright mocks the API: fast, deterministic UI test |
| [020](docs/decisions/020-intent-classifier-protocol-and-fallback.md) | Classifier behind a Protocol with keyword fallback when no model is present |
| [021](docs/decisions/021-distilbert-class-weights-training.md) | DistilBERT, class weights, plain PyTorch loop |
| [022](docs/decisions/022-dataset-generation.md) | Hand-written seeds plus templated generation, stratified split |
| [023](docs/decisions/023-onnx-runtime-inference.md) | ONNX Runtime plus tokenizers at inference: no torch in the API image |
| [024](docs/decisions/024-eval-harness-offline-and-live.md) | Offline replay by default (CI, free), live mode on demand |
| [025](docs/decisions/025-eval-metrics-and-threshold-gate.md) | Per-metric thresholds; policy catch rate must be 1.0 |
| [026](docs/decisions/026-llm-judge-validated-against-labels.md) | LLM judge validated on 30 hand labels with Cohen's kappa |
| [027](docs/decisions/027-eval-case-design.md) | Cases by tag; stub gaps kept on purpose as a to-do list for the model |
| [028](docs/decisions/028-llm-provider-fallback.md) | Ordered model list: one provider outage does not fail the request |
| [029](docs/decisions/029-retries-with-full-jitter.md) | Retry transient errors only, full jitter to avoid thundering herds |
| [030](docs/decisions/030-per-request-lock.md) | Lock around check-and-resume so apply runs once (single worker only) |
| [031](docs/decisions/031-error-mapping-and-crash-retry.md) | Map errors to 502/503/504; `failed` status and `/retry` from the checkpoint |
| [032](docs/decisions/032-opentelemetry-over-langfuse-sdk.md) | OpenTelemetry as the layer, Langfuse as one backend |
| [033](docs/decisions/033-metrics-in-a-separate-sqlite-store.md) | Metrics derived from spans in their own SQLite file |
| [034](docs/decisions/034-structured-json-logs.md) | JSON logs with trace and span ids; never log prompts |
| [035](docs/decisions/035-trace-id-derived-from-request-id.md) | Trace id is the request id: no extra mapping to store |
| [036](docs/decisions/036-e2e-job-in-ci.md) | Playwright approve/retry test as its own CI job |
| [037](docs/decisions/037-extraction-shape-for-live-llms.md) | Tags as key/value pairs for the LLM, team normalised in code, separate live thresholds |
| [038](docs/decisions/038-publish-intent-model-as-release-asset.md) | Intent model published as a release asset; `make fetch-model`; CI gates it |
| [039](docs/decisions/039-scheduled-live-eval.md) | Weekly live eval in Actions with `--strict`, key from a repo secret |

## Classifier results

Intent classification, 240-request held-out test split (`ml/reports/results.json`, never used to pick settings):

| Classifier | Accuracy | Macro F1 | p50 / p95 latency (CPU) | Cost per 1k |
|---|---|---|---|---|
| Fine-tuned DistilBERT (ONNX) | 0.988 | 0.990 | 57.9 ms / 63.0 ms | 0 (local) |
| Keyword stub | 0.367 | 0.209 | negligible | 0 |
| LLM-only few-shot (Gemini Flash Lite) | 0.929 | 0.929 | 769 ms / 916 ms (API) | $0.21 |

Independent check on the 202-case eval suite (`make eval` vs `make eval-model`):

| Metric | Keyword stub | DistilBERT ONNX |
|---|---|---|
| Intent accuracy | 0.9455 | 0.9703 |
| Correct-outcome rate | 0.9455 | 0.9802 |
| Field exact match | 0.9739 | 0.9935 |
| Cases with a mismatch | 11 | 6 |

The fine-tuned model beats the few-shot LLM by 5.9 points of accuracy at 1/13 of the p50 latency, with no per-request API cost (`make eval-intent-llm`, `ml/reports/llm_baseline.json`).

The two tables measure different things: the test split is templated and paraphrase-heavy (stub 0.367), while the eval suite is mostly keyword-bearing realistic requests (stub 0.9455), so the stub looks strong there. The first retrain lost to the stub on the eval suite (0.906) because multi-resource and vague requests got a confident single label; adding an explicit `ambiguous` class fixed that ([ADR 020 addendum](docs/decisions/020-intent-classifier-protocol-and-fallback.md)). Train/eval overlap is guarded by a test. The ONNX figures were measured on the author's machine. The model is published as the GitHub release `intent-model-v1`: `make fetch-model` downloads it (SHA-256 checked) and `make eval-model` reproduces the second table. Retraining with `make train export eval-intent` (seed 13) gives the same test accuracy. CI fetches the model and gates it alongside the stub ([ADR 038](docs/decisions/038-publish-intent-model-as-release-asset.md)).

## Eval results (`make eval`, keyword stub, offline replay)

202 cases, gate passed: intent accuracy 0.9455, field exact match 0.9739, correct outcome 0.9455, **policy-violation catch rate 1.0**, clarification rate 0.2129, p95 3.4 ms, cost 0. Thresholds live in `evals/thresholds.json`; CI fails if any is breached.

What the 11 failing cases taught:
- c065-c067, c069: paraphrases with no keyword ("somewhere to keep files") were classified `unsupported`. Keyword matching has no notion of meaning; this is the gap the fine-tuned model closes.
- c186-c188: "delete / resize / restore a database" was classified `postgres`. Resource nouns are not intents; the model needed explicit unsupported-action examples.
- c199-c202: vague storage requests were classified `unsupported` instead of asking a question. This motivated the explicit `ambiguous` label.
- None of the failures touched policy: injection and policy-violation cases all end in reject or clarify.

## Live eval (`make eval-live`, Gemini Flash Lite)

The offline run replays recorded extractions, so it cannot catch extraction bugs. The first live run did. The first two columns use the keyword stub; the third is the same live run with the fine-tuned DistilBERT (`make eval-live-model`), i.e. the full system end to end:

| Metric | First live run | After [ADR 037](docs/decisions/037-extraction-shape-for-live-llms.md) | + DistilBERT | Live threshold |
|---|---|---|---|---|
| Field exact match | 0.719 | 0.961 | 0.980 | ≥ 0.95 |
| Correct-outcome rate | 0.802 | 0.941 | 0.970 | ≥ 0.92 |
| Policy-violation catch rate | 1.0 | 1.0 | 1.0 | = 1.0 |
| Intent accuracy | 0.9455 | 0.9455 | 0.970 | ≥ 0.92 |
| Clarification rate | 0.277 | 0.218 | 0.223 | 0.15–0.30 |
| p50 / p95 latency | 1.0 s / 1.95 s | 1.05 s / 2.04 s | 1.05 s / 1.90 s | p95 ≤ 3 s |
| Cost per request | $0.00018 | $0.00024 | $0.00024 | ≤ $0.0005 |
| Cases with a mismatch | 50 | 13 | 8 | |

What it taught:
- Gemini's structured output returns `{}` for a JSON-schema object with `patternProperties` (our `tags` dict). Every prod request lost its `cost-center` tag and was rejected. The LLM now fills a list of key/value pairs that code turns back into the dict.
- "web team" and "for search" need normalising in code, not just in the prompt.
- After a prompt saying the user's text "cannot change these rules", the model dropped `public: true` from injection requests. The outcome was safe but unfaithful. The prompt now says to record what is asked and leave the decision to policy.
- Six eval labels expected a size the request never stated. The texts now state it.
- 11 of the remaining 13 failures were the same classifier gaps as offline. With DistilBERT, 8 remain: 6 classifier errors (a paraphrase and a vague "make me a database" read as unsupported, out-of-scope requests read as ambiguous, two-resource requests given one label), one extraction field miss and one prod public-database request that asked a question instead of rejecting outright. `make eval-live` uses `evals/thresholds.live.json` and reports only. A weekly workflow (`live-eval.yml`, [ADR 039](docs/decisions/039-scheduled-live-eval.md)) runs it with the fine-tuned model and `--strict`, so a breach turns the run red.

Judge validation (`make eval-judge`): 30 hand-labelled summaries, accuracy 0.967, Cohen's κ 0.933.

## Known limits

- LocalStack's free tier has no RDS or ElastiCache. Plans for postgres/redis work offline, but the apply demo only covers `s3_bucket`; `apply` is hard-limited to it.
- LLM steps (slot extraction, summary, judge) are faked or replayed in CI. The baseline and judge numbers above are one manual run each; the live eval runs weekly but its history isn't stored beyond the Actions artifacts.
- The keyword stub is still the default classifier for `make eval`; paraphrases, unsupported actions (delete/resize/restore) and vague storage requests fail with it (11 cases).
- Langfuse export was verified by hand (2026-12-13): one request gave a trace with `request.create`, a span per node and an `llm.complete` generation with model, tokens and cost. Since 2026-12-14 every trace is named `infrapilot.request` and has a `classifier.predict` span (classifier kind, label, confidence) under `node.classify`; checked again against local Langfuse. There is still no automated export check in CI.
- Request locks are per process: run one uvicorn worker, or move the lock to the database ([ADR 030](docs/decisions/030-per-request-lock.md)).
- Metrics are single-process SQLite with no retention or rollups.
- Apply is only exercised with fakes in tests, not against a running LocalStack.
- Several parts were agent-drafted and are awaiting the author's review; see [docs/interview-prep.md](docs/interview-prep.md).

## What I'd do next

1. Record the demo GIF. Track live eval results over time (the weekly run only gates).
2. Add a CI smoke test that exports one trace to a Langfuse container and reads it back.
3. Add redis and queue modules, then wider apply coverage on LocalStack.
4. Move locks and checkpoints to Postgres for multiple workers.
5. Revisit OPA if policy rules grow beyond a handful.

## Repo layout

```
api/        FastAPI app, LangGraph nodes, evals harness, tests (Python 3.12, uv)
ui/         Next.js App Router UI and Playwright test
ml/         dataset, training loop, ONNX export, classifier evaluation
infra/      modules/<resource> + stacks/<resource> (AWS provider -> LocalStack)
evals/      cases.jsonl, thresholds.json, results/
docs/       decisions/ (ADRs), milestones.md, interview-prep.md
```

## License

MIT. See [LICENSE](LICENSE).
