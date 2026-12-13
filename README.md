# InfraPilot

Platform teams spend hours turning "I need a small Postgres in staging for payments" into correct, policy-compliant Terraform. InfraPilot is an agent that does that translation, shows the plan, cost and policy warnings, and waits for a human to approve before anything is applied.

> **Status:** milestone 1 of 8 (skeleton) is done. See [docs/milestones.md](docs/milestones.md).

## How it works (target architecture)

```
Next.js UI (chat, plan viewer, approval, eval dashboard)
   | SSE stream of typed events
FastAPI backend
   |-- LangGraph workflow
   |     classify -> extract_slots -> [clarify?] -> validate -> policy_check
   |       -> render_tfvars -> terraform_plan -> summarise -> await_approval -> apply (LocalStack only)
   |-- Fine-tuned intent classifier (ONNX)
   |-- LLM access via LiteLLM with provider fallback
   |-- OpenTelemetry -> Langfuse
Terraform modules pointed at LocalStack. Never a real cloud account.
```

The LLM never writes Terraform. It only fills typed, validated fields; policy runs in code after the LLM, so prompt injection can't bypass it.

## Run it locally

Prerequisites: Docker, [uv](https://docs.astral.sh/uv/), Node 22, Terraform ≥ 1.6, and a free LocalStack auth token ([why](docs/decisions/003-localstack-explicit-endpoints.md)).

```bash
cp .env.example .env          # add LOCALSTACK_AUTH_TOKEN
make up                       # LocalStack + API + UI
open http://localhost:3001    # UI shows dependency status
```

Without Docker:

```bash
make install
make test                     # unit tests, no Terraform needed
make test-integration         # plans every stack in a temp dir
make plan                     # terraform plan for infra/stacks/postgres
make dev-api                  # :8000
make dev-ui                   # :3001
make langfuse-up              # optional, Langfuse on :3000
```

## Repo layout

```
api/        FastAPI app and tests (Python 3.12, uv)
ui/         Next.js App Router UI
infra/      modules/<resource> + stacks/<resource> (AWS provider -> LocalStack)
docs/       decisions/ (ADRs), milestones.md
```

## Design decisions

| # | Decision |
|---|---|
| [001](docs/decisions/001-monorepo-layout.md) | One repo, split by deployable |
| [002](docs/decisions/002-python-uv-fastapi-pydantic.md) | Python 3.12, uv, FastAPI, Pydantic v2 |
| [003](docs/decisions/003-localstack-explicit-endpoints.md) | LocalStack with explicit provider endpoints |
| [004](docs/decisions/004-terraform-modules-and-offline-plans.md) | Modules + stacks; plans that run without LocalStack |
| [005](docs/decisions/005-langfuse-upstream-compose.md) | Self-hosted Langfuse from its upstream compose |
| [006](docs/decisions/006-nextjs-app-router.md) | Next.js App Router with Tailwind |
| [007](docs/decisions/007-ci-pipeline.md) | Four parallel CI jobs |
| [020](docs/decisions/020-intent-classifier-protocol-and-fallback.md) | Intent classifier behind a Protocol, keyword fallback |
| [021](docs/decisions/021-distilbert-class-weights-training.md) | DistilBERT fine-tune with class weights |
| [022](docs/decisions/022-dataset-generation.md) | Templated dataset, LLM generation stubbed |
| [023](docs/decisions/023-onnx-runtime-inference.md) | ONNX export, onnxruntime + tokenizers inference |

## Results

### Intent classifier results

Test split: 206 requests (stratified 20%, seed 13, never used for tuning). Latency is one request, one CPU thread, this laptop.

| Classifier | Accuracy | Macro F1 | p50 / p95 latency | Cost per 1k requests |
|---|---|---|---|---|
| Fine-tuned DistilBERT (ONNX, CPU) | 0.985 | 0.986 | 52.8 / 54.8 ms | $0 (local CPU) |
| Keyword stub | 0.408 | 0.243 | under 0.01 ms | $0 |
| LLM-only few-shot (gemini-flash-lite) | pending (needs API key) | pending | pending | pending |

Notes:
- The keyword stub scores low here because only postgres and s3_bucket have keywords; every other type is scored as `unsupported`.
- The dataset is templated from 320 hand-written seeds (no LLM key was available, ADR 022), so 98.5% is an upper bound. On the independent 202-case eval suite (`make eval-model`) the model gets intent accuracy 0.906 vs 0.9455 for the keyword stub, but correct-outcome rate 0.955 vs 0.9455. It was trained on single-resource requests, so it confidently picks one label for "a database and a bucket" (the graph still asks a clarifying question from missing slots) and rejects vague storage requests instead of clarifying.
- Reproduce: `make ml-install data train export eval-intent`; the LLM row with `GEMINI_API_KEY=... make eval-intent-llm`.
- Details: ADRs 020-023, `ml/reports/`, `ml/runs.csv`.

## Known limits

- Postgres and Redis are plan-only: RDS and ElastiCache aren't on LocalStack's free tier. The apply demo uses S3 or SQS.
- Local Terraform state per request; no remote backend.
