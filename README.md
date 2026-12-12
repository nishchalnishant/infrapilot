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
make test-integration         # plans the postgres stack in a temp dir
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

## Results

Classifier comparison, eval results and the demo GIF land here in milestones 4, 5 and 8.

## Known limits

- Postgres and Redis are plan-only: RDS and ElastiCache aren't on LocalStack's free tier. The apply demo uses S3 or SQS.
- Local Terraform state per request; no remote backend.
