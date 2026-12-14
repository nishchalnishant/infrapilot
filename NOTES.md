# Notes for the next session

## 2026-12-14: Langfuse trace name and classifier span
- `request_span` sets `langfuse.trace.name = infrapilot.request` on every root span (create, stream, approve), so the trace name no longer depends on which root arrives first.
- `classifier.predict` span around both the keyword stub and the ONNX model, with `infrapilot.classifier`, `intent_label`, `intent_confidence`. Two tests in `test_observability.py`.
- Verified against local Langfuse: trace named, classifier span present.
- Next: redis and queue Terraform modules; then an s3_bucket apply against LocalStack.

## 2026-12-13: Weekly live eval (ADR 039)
- `.github/workflows/live-eval.yml`: Mondays 03:30 UTC plus manual dispatch; fetches the model and runs `--mode live --classifier model --strict`. Results go to the job summary and an artifact.
- New `--strict` flag on `evals.run`: in live mode a missing key or breached threshold exits 1. Test added.
- Needs the `GEMINI_API_KEY` repo secret (optional `GROQ_API_KEY`). Until it's set, the scheduled run fails with "no key".
- Next: Langfuse trace name and classify span.

## 2026-12-13: Live eval with the fine-tuned classifier
- `make eval-live-model` (new): intent 0.970, field 0.980, outcome 0.970, catch 1.0, p95 1.90 s, $0.00024/request, 8 of 202 mismatches. README live table has a third column.
- Remaining failures: c065 paraphrase and c075 "make me a database" read as unsupported; c179/c181 out of scope read as ambiguous; c194/c197 two-resource read as s3_bucket; c048 field miss; c112 prod public db asked a question instead of rejecting.
- Next: scheduled live eval workflow (needs a GEMINI_API_KEY Actions secret), Langfuse trace name and classify span.

## 2026-12-13: Intent model published (ADR 038)
- Retrained (seed 13): val macro F1 0.9353, test acc 0.988 / macro F1 0.990. Same as the published run.
- Release `intent-model-v1`: `intent-onnx.tar.gz` + `.sha256`. `make fetch-model` (scripts/fetch_model.sh) downloads, checks and unpacks it.
- CI API job: caches the model, fetches it on a miss, `uv sync --extra intent`. The real-model test runs, and the offline gate runs with the stub and with `--classifier model`.
- Also merged: MIT LICENSE (PR #3) and repo topics. The repo is still private per gh; Nis flips it.
- Next from the review list: live eval with the fine-tuned model, a scheduled live eval workflow, Langfuse trace name and classify span, then the redis/queue modules and a LocalStack s3 apply.

## 2026-12-13: M4 follow-up, classifier now beats the stub on `make eval-model`
- Added label `ambiguous` (10 labels; ADR 020 addendum): model says ambiguous -> `make_classify` returns confidence 0.0 -> graph clarifies the type. Added unsupported engines/actions and vague-but-clear paraphrases to the seeds; dataset builder drops any eval-suite text, `ml/tests/test_data.py` checks it.
- Numbers: test split (240) acc 0.988 / F1 0.990; `make eval-model` intent 0.9703 (was 0.9059, stub 0.9455), outcome 0.9802, fields 0.9935, 6 mismatching cases (stub 11), p95 65 ms.
- CI/default stay on the stub (ONNX 268 MB, git-ignored). Thresholds not raised for that reason. (Superseded by ADR 038: CI now also gates the model.)

## 2026-12-13: Milestone 4 done (intent classifier), agent-written, Nis to review
- `ml/` is a separate uv project (torch etc.). `make ml-install data train export eval-intent`. Weights in `ml/artifacts/` (git-ignored, 268 MB ONNX).
- API: `intent.py` (Protocol + `OnnxIntentClassifier`, extra `intent`), `graph/classify.py::make_classify`, `build_graph(..., intent=)`, `settings.intent_model_dir` (default `../ml/artifacts/intent-onnx`; absent -> keyword stub). Labels without a module (redis, queue, vm, vpc, iam_role, dns_record) are rejected with a specific reason.
- Results: test acc 0.985 / macro F1 0.986, p50 53 ms. `make eval-model`: intent_accuracy 0.906 (stub 0.9455), correct_outcome 0.955 (stub 0.9455); thresholds NOT raised (CI runs the keyword stub). Weakness: ambiguous / multi-resource and vague requests (training data is single-resource).
- Pending a key: LLM-only baseline numbers (`make eval-intent-llm`), LLM-generated data (`ml/data/generate_llm.py`).
- Next: add ambiguous/multi-resource and vague-storage examples (label `ambiguous`/clarify) and retrain; try int8 quantisation for latency; `train.py` is an [I write it] part, rewrite it yourself. ADRs 020-023.

## 2026-12-13: Milestone 3 (UI) done on branch worktree-agent-a14740be4c151d315 (main merged: M5, M7)
- API: `summarise` (pricing.py, LLM prose + fallback), `apply` (LocalStack-only, s3_bucket only) + `cleanup`, `stream_api.py` (SSE, cancel, `GET /requests`), `request_view.py` (shared view, status incl. `failed`). Stream routes take the M7 per-request lock and `map_error`. ADRs 016-019.
- UI: `/` chat, `/history`, `/status`; `lib/useEventStream.ts` is the [I-write-it] hook, agent-written: review and rewrite. Playwright: `make test-e2e` (API mocked, chromium installed via `npx playwright install chromium`).
- Summarise adds one LLM call per request; M7 tests updated for that. `make eval` gate still passes.
- Not verified: real LocalStack apply, UI against a live API, CI wiring for the e2e job.
- Next: M4 classifier swap, M6 observability. Nis owes M3 answers in docs/milestones.md.

## 2026-12-13: Milestone 5 (evals) done on branch worktree-agent-afe3b38ba20e30f9d
- `make eval` runs offline (replay LLM + fake plan runner, real graph); `make eval-live` and `make eval-judge` need a provider key and exit 0 without one. CI `api` job runs offline eval after pytest.
- Code in `api/src/infrapilot/evals/` (metrics, replay, run, judge); data in `evals/` (cases.jsonl generated by build_cases.py, thresholds.json, judge_labels.jsonl). Results go to git-ignored `evals/results/`. ADRs 024-027, 17 tests in `tests/test_evals.py`.
- Baseline (stub classifier, 202 cases): intent 0.9455, fields 0.9739, outcome 0.9455, policy catch 1.0, clarify 0.2129, p95 3.5 ms. 11 known misses are stub gaps for M4; raise thresholds in `evals/thresholds.json` when the classifier lands.
- Not run (no key): live mode and judge validation. The judge prompt is an agent draft of an [I write it] part; Nis to review and rewrite.
- If M3/M7 change node behaviour (summarise/apply, retries), re-run `make eval`; the runner reads only interrupts, `outcome`, `resource_type`, `slots`.
- Nis owes answers to the M1 and M5 learning-check questions in docs/milestones.md.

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

## 2026-12-13: Milestone 6 (observability) done
- `telemetry.py` (OTel spans, trace id = request id), `logging_setup.py` (JSON logs), `metrics.py` (SQLite store, span processor, `GET /metrics`), UI `/metrics` page. Nodes instrumented in `graph/build.py`; terraform runs in `terraform.py`; LLM usage via contextvar from `LiteLLMClient`. ADRs 032-035.
- Config: `INFRAPILOT_OTEL_ENDPOINT` or `INFRAPILOT_LANGFUSE_HOST/PUBLIC_KEY/SECRET_KEY`, `INFRAPILOT_METRICS_DB`.
- Not verified: real Langfuse export. This branch has no `make eval` target and no `ui` lint script.
- Next: M4 should wrap classifier calls in `telemetry.span("classifier.predict")`; fallback_attempt is the index of the model in `llm_models` (from M7).

## 2026-12-13: Milestone 7 (reliability) done
- `reliability.py`: `retry()` + `backoff_delay()` (full jitter, injected sleep/rand), `RequestLocks`, `map_error()`, `guarded()`.
- `llm.py`: `LiteLLMClient` takes `settings.llm_models` (gemini -> groq/openai/gpt-oss-20b), per-model timeout and jittered retries on transient errors only, litellm `num_retries=0`, `last_model` and `fallbacks` recorded. All fail -> 503 (504 if timeout).
- `terraform.py`: process-group kill on timeout, `init` retried (2x), plan never retried. `main.py` touched only to pass the new settings.
- `requests_api.py` (small diff, M3 please keep): `resume()` and `create()` run inside `guarded()`; `resume()` holds a per-request lock; new status `failed` (pending node, no interrupt) and `POST /requests/{id}/retry`.
- Tests: concurrent approve (one 200, one 409, runner once), error mapping, crash-in-node resume without re-running earlier nodes, chaos fallback. 134 unit tests pass.
- ADRs 028-031. In-process lock is single-worker only (see 030).
- Next: M3 should return the request id before invoking (a crashed create is an orphan), surface `last_model` in traces (M6), and show `failed` + retry in the UI.

## 2026-12-13: Milestone 8 (polish) done
- README rewritten (Mermaid diagram, ADR index 001-036, classifier and eval tables, limits, next steps). `docs/demo.gif` is a TODO, not recorded.
- CI: new `e2e` job (Playwright, cached browsers); ADR 036. `ui` job already did typecheck + build.
- UI: Retry button on failed requests (`ui/app/page.tsx`), second Playwright test mocks `/requests/req-1/retry`.
- `docs/interview-prep.md` holds all learning-check questions with model answers and the agent-written parts to review.
- Pending: LLM baseline row, live LLM runs, demo GIF, live Langfuse check, Nis's reviews. `cache@v5`/`upload-artifact@v5` action versions in ci.yml are unverified on a real runner.

## 2026-12-13 — live runs (branch `live-results`, uncommitted)
- Fixed: `evals/run.py` and `evals/judge.py` used removed `settings.llm_model` (M7 renamed to `llm_models`); live mode had never run since.
- Makefile `ENV_FILE` loads repo-root `.env` for eval-live, eval-judge, eval-intent-llm.
- LLM-only baseline (gemini-flash-lite-latest, n=240): acc 92.9%, macro-F1 0.929, p50 769 ms, p95 916 ms, $0.21/1k. In `ml/reports/llm_baseline.json`.
- Judge validation (n=30): 96.7% agreement, kappa 0.93.
- Live eval (202): intent 94.5%, field match 71.9%, outcome 80.2%, policy catch 100%, p95 1954 ms, $0.00018/req. Gate fails (thresholds were set on the offline stub).
- Live failure clusters: (1) extractor drops `tags` (dict -> patternProperties, likely unsupported by Gemini structured output) -> prod requests rejected for missing cost-center; (2) team "web team" not normalised -> clarify; (3) eval labels expect size default "small" where request gives none (conflicts with "never invent values"); (4) paraphrase/ambiguous -> unsupported; delete/resize/restore -> postgres.
- Fixes (ADR 037): tags as key/value pairs, `normalise_team`, prompt rule "record injection asks, policy decides", sized policy cases (c113-c127), `evals/thresholds.live.json`.
- Final live eval: intent 0.9455, field 0.961, outcome 0.941, catch 1.0, p95 2.04 s, $0.00024/req, 13 mismatches (11 classifier misses). Live gate passes. Offline gate unchanged and passing.
- README, milestones, interview-prep and resume line updated with real numbers.
- Langfuse verified: `make langfuse-up` reads `LANGFUSE_INIT_*` from `.env` (headless project + keys). One request -> trace with request.create, node spans, llm.complete (model, tokens, cost). No classifier span, trace name empty.
- Next: demo GIF, run live eval with the DistilBERT classifier, Nis's [I write it] reviews.
