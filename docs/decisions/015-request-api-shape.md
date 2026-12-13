# 015. Request API: thread id as request id, one view for every step

**Status:** accepted (milestone 2)

## Context
The graph pauses (clarify, approval) and resumes across HTTP calls, possibly across restarts. The API needs to start a request, feed it answers and decisions, and show where it is, without a second store that could drift from the checkpoints.

## Decision
- `POST /requests` creates a UUID and runs the graph on that thread. The request id *is* the LangGraph thread id; the SQLite checkpointer is the only store.
- `POST /requests/{id}/answer` and `POST /requests/{id}/approve` resume the thread. `GET /requests/{id}` reads `graph.get_state()`.
- Every endpoint returns the same `RequestView`: `status` is `needs_answer`, `needs_approval` or `done`, derived from the pending interrupt, plus the question, resource, plan, violations, outcome and approval.
- Bodies are strict (`extra="forbid"`). `approved` is a `StrictBool`, so `"yes"` is a 422 rather than a silent rejection; answers can't be blank (a falsy resume value isn't a resume, ADR 014).
- 404 for an unknown id; 409 when the request isn't paused at the step being called (e.g. approving twice).
- The real graph is built lazily on first request, so importing the app (tests, `/health`) opens no SQLite file and loads no LiteLLM. Tests inject a graph with fakes.

## Alternatives
- **Separate requests table** (status, timestamps): useful for the history page later, but now it would duplicate what the checkpoint already says. Add it in milestone 6 if listing by date needs it.
- **One `POST /requests/{id}/resume` with a free-form body**: fewer routes, but the server can't validate the body against the step, and a typo'd approval could resume a question.
- **Async jobs (return 202, poll)**: the right shape once plans take minutes and the UI streams; milestone 3 replaces this with SSE.

## Consequences
- Endpoints are synchronous: a request holds a worker thread while `terraform plan` runs (up to `terraform_timeout_s`).
- The 409 check and the resume aren't atomic: two simultaneous approvals of the same request could both pass the check. Fine for a single-user demo; milestone 7 (reliability) should add a per-thread lock.
- LLM or Terraform exceptions that escape the graph are plain 500s for now; milestone 7 maps them.
