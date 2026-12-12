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
