# 016. Summarise with a price table, apply only the saved plan on LocalStack

**Status:** accepted (milestone 3)

## Context
After `terraform_plan` the approver needs a readable summary and a cost, and after approval something has to apply. Both are risky in different ways: an LLM can invent a price, and an apply can hit a real account.

## Decision
- `summarise` runs between `terraform_plan` and `await_approval`. The cost comes from `pricing.py`, a static table of rough public list prices per resource type and size (postgres small/medium/large; s3 is usage-priced, so $0 at creation). The LLM only writes the sentences, from the parsed plan alone (not the user's request). If the call fails or returns junk, a deterministic summary is used, so a flaky provider never fails a request that has a good plan.
- `apply` runs only when `approval == "approved"`, and applies the saved `plan.bin` (`terraform apply plan.bin`), so what runs is exactly what was shown. It sets `applied: True` and skips if that is already set, so a re-run of the node can't apply twice (Terraform would also refuse a stale plan).
- Guards, in code: the runner refuses any stack outside `APPLYABLE_STACKS = {s3_bucket}` (RDS/ElastiCache aren't on LocalStack's free tier); refuses unless both the runner's `localstack_url` and the `localstack_endpoint` recorded in the plan's tfvars have a local host (`localhost`, `127.0.0.1`, `localstack`, `host.docker.internal`); and runs with static fake credentials and no AWS profile. The runner now writes `localstack_endpoint` into the tfvars so the endpoint in `plan.bin` is the configured one. An approved postgres request ends with outcome `error` and a reason, not a silent skip.
- A `cleanup` node deletes the run's workdir after apply or rejection. It refuses any path that isn't a direct child of the work root named `infrapilot-*`.
- New outcomes: `applied`, `cancelled`.

## Alternatives
- **LLM estimates cost**: no table to maintain, but numbers can't be defended. A table can be wrong, but visibly and in one place.
- **Apply a fresh plan**: simpler, but the approver would approve one plan and apply another.
- **Allow-list by provider config only (trust the stack's HCL)**: one misedit of `main.tf` would reach AWS. The Python check on the endpoint is independent of the HCL.
- **Keep the workdir for debugging**: leaks tfvars and state on disk; failed runs are logged by reason instead.

## Consequences
- The price table goes stale; the file says how it was made. Evals (milestone 5) can pin the numbers.
- Real-LocalStack apply isn't covered by an automated test (needs an auth token); the guard and the saved-plan wiring are unit-tested with a fake `_run`.
