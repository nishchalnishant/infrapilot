# Notes for the next session

## 2026-12-12: Milestone 2, step 1 done (resource models + s3_bucket)
- `api/src/infrapilot/resources.py`: Postgres/S3 request models, enums, `MODELS` registry. 21 contract tests in `tests/test_resources.py`.
- New `infra/modules/s3_bucket` + `infra/stacks/s3_bucket` (private, encrypted, optional versioning, path-style for LocalStack).
- `tests/test_postgres_plan.py` -> `tests/test_stack_plans.py`, now plans both stacks (offline, passing).
- ADR 008. Committed.

## 2026-12-12: Milestone 2, step 2 done (graph skeleton)
- `llm.py` (`LLMClient` protocol + `LiteLLMClient`), `graph/state.py`, `graph/classify.py` (keyword stub, 0.9 / 0.5 confidence), `graph/extract.py` (nullable draft model sent as JSON schema), `graph/build.py` (classify -> extract_slots; low confidence ends for now, clarify comes in step 4).
- Settings: `llm_model`, `llm_timeout_s`, `llm_num_retries`, `classify_threshold`.
- Tests use `tests/fakes.py::FakeLLM`. 50 unit tests pass. ADRs 009-011.

## Next (M2 plan, agreed with Nis)
1. ~~Graph state, classify, extract_slots~~ done.
- Step 3 (uncommitted): validate, policy_check, render_tfvars, terraform_plan nodes wired into build.py; TerraformRunner (per-request workdir, timeout, saved plan.bin); ADRs 012-013. `policy.py` has a ROUGH DRAFT by Claude at Nis's request: Nis to review/rewrite and defend it. 91 unit + 4 integration tests pass (integration ~2 min, provider downloads).
- Step 4 (done, uncommitted at time of writing): `graph/human.py` (clarify with templated questions, MAX_QUESTIONS=3; await_approval fails closed), `graph/checkpoint.py` (SqliteSaver + msgpack allow-list for state enums), routing in `build.py` (low confidence / validate problems -> clarify -> classify or extract_slots; plan -> await_approval unless error). Apply deferred to M3. ADR 014. Gotcha: `Command(resume=None)` and `{}` count as "no resume".
- Step 5 done: `requests_api.py` (`POST /requests`, `GET /requests/{id}`, `POST .../answer`, `POST .../approve`), request id = thread id, graph built lazily in `main.default_graph_factory`. ADR 015. Known gaps: sync endpoints, non-atomic 409 check, raw 500s.
- Next: step 6 = 5 interview questions + docs/milestones.md + CLAUDE.md status.
3. `clarify` + `await_approval` interrupts, SQLite checkpointer (ADR), restart-resume test.
4. FastAPI endpoints: POST /requests, /requests/{id}/answer, /requests/{id}/approve.
5. Injection test, 5 interview questions, update docs/milestones.md.
- Nis still owes answers to the 5 M1 learning-check questions in docs/milestones.md.

## 2026-12-13: Milestone 7 (reliability) done
- `reliability.py`: `retry()` + `backoff_delay()` (full jitter, injected sleep/rand), `RequestLocks`, `map_error()`, `guarded()`.
- `llm.py`: `LiteLLMClient` takes `settings.llm_models` (gemini -> groq/openai/gpt-oss-20b), per-model timeout and jittered retries on transient errors only, litellm `num_retries=0`, `last_model` and `fallbacks` recorded. All fail -> 503 (504 if timeout).
- `terraform.py`: process-group kill on timeout, `init` retried (2x), plan never retried. `main.py` touched only to pass the new settings.
- `requests_api.py` (small diff, M3 please keep): `resume()` and `create()` run inside `guarded()`; `resume()` holds a per-request lock; new status `failed` (pending node, no interrupt) and `POST /requests/{id}/retry`.
- Tests: concurrent approve (one 200, one 409, runner once), error mapping, crash-in-node resume without re-running earlier nodes, chaos fallback. 134 unit tests pass.
- ADRs 028-031. In-process lock is single-worker only (see 030).
- Next: M3 should return the request id before invoking (a crashed create is an orphan), surface `last_model` in traces (M6), and show `failed` + retry in the UI.
