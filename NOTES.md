# Notes for the next session

## 2026-12-12: Milestone 2, step 1 done (resource models + s3_bucket)
- `api/src/infrapilot/resources.py`: Postgres/S3 request models, enums, `MODELS` registry. 21 contract tests in `tests/test_resources.py`.
- New `infra/modules/s3_bucket` + `infra/stacks/s3_bucket` (private, encrypted, optional versioning, path-style for LocalStack).
- `tests/test_postgres_plan.py` -> `tests/test_stack_plans.py`, now plans both stacks (offline, passing).
- ADR 008. Not committed yet.

## Next (M2 plan, agreed with Nis)
1. Graph state + keyword stub `classify` + `extract_slots` (LiteLLM structured output behind an `LLMClient` protocol, fake in tests). ADRs: LangGraph, LiteLLM/structured output, fake-LLM testing.
2. `validate`, `policy_check` (**Nis writes `policy.py`**: give him the interface `check(resource) -> list[Violation]` and failing tests; rules: no public, no large in staging, required tags), `render_tfvars`, `terraform_plan` (from `_plan` in test_stack_plans.py).
3. `clarify` + `await_approval` interrupts, SQLite checkpointer (ADR), restart-resume test.
4. FastAPI endpoints: POST /requests, /requests/{id}/answer, /requests/{id}/approve.
5. Injection test, 5 interview questions, update docs/milestones.md.
- Nis still owes answers to the 5 M1 learning-check questions in docs/milestones.md.
