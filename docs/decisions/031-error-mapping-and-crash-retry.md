# 031. Error mapping and retrying a crashed request

**Status:** accepted (milestone 7)

## Context
Exceptions escaping the graph were plain 500s, sometimes with internals. And a node that raised after a checkpoint left the request reporting `done`: after a failed resume LangGraph keeps the pending node in `snapshot.next` but no interrupt, so `view()` read it as finished.

## Decision
- `reliability.guarded()` (context manager used by the request endpoints) maps domain errors to `HTTPException` with a fixed message: `LLMUnavailableError` 503, `LLMTimeoutError` 504, `TerraformTimeoutError` 504, `TerraformError` 502. The original exception stays in the chain for server logs. Unknown exceptions are not caught (still 500, and a bug should look like one).
- Terraform failures inside the graph's `terraform_plan` node already become `outcome=error` with a reason; the 502 covers a runner error that escapes some other way.
- A request with a pending node but no interrupt is `status="failed"`. `POST /requests/{id}/retry` re-invokes the thread with `None` input, which continues from the last checkpoint at the failed node; earlier nodes do not re-run (tested, including across a simulated restart).
- 409 for approve/answer on a failed request.

## Alternatives
- **FastAPI `exception_handler`s on the app**: global and tidy, but they'd live in `main.py`, which other milestones edit heavily; the context manager keeps the change inside the router. Either is fine.
- **Automatic retry on failure**: risks repeating a side effect; the user (or UI) should choose.

## Consequences
- A create that crashes after its first checkpoint returns an error with no request id, so the orphan thread can't be retried by the client. M3 should generate the id before invoking and return it in the error/event stream.
- `reason` text for node-level errors (e.g. Terraform stderr tail) is still shown in the view; consider redacting before exposing beyond a trusted user.
