# 017. SSE streaming, cancel and history endpoints

## Context
The UI must show each graph node as it runs, let the user abort, and list past requests. Plain JSON endpoints (ADR 015) block until the next pause.

## Decision
- Add POST variants that return `text/event-stream`: `/requests/stream`, `/requests/{id}/answer/stream`, `/requests/{id}/approve/stream`. The JSON endpoints stay (tests, scripts).
- Typed events, each with the request id: `node_started`, `node_finished` (node name only, never state), `question`, `plan_ready`, `done`, `error` (generic message, no internals). The last event is always the `RequestView`, so the UI needs no extra GET.
- Source is `graph.stream(stream_mode=["tasks","updates"])`: "tasks" gives node starts, "updates" gives finishes. The graph is sync, so each step runs in a worker thread (`anyio.to_thread`) and the async generator checks `request.is_disconnected()` and an in-process cancel flag between nodes.
- Cancel: client abort or `POST /requests/{id}/cancel`. A running stream stops after the current node; a paused request is cancelled directly. Both call `update_state(outcome=cancelled, as_node="cleanup")`, which clears the pending interrupt durably, then delete the workdir. A finished request returns 409.
- `GET /requests` lists the newest 50 thread ids from the checkpointer (`checkpointer.list`) as `RequestView`s.
- Code lives in `stream_api.py`, registered by one line in `make_router`, to keep `requests_api.py` small.

## Alternatives
- GET `/requests/{id}/events` (EventSource): native reconnect, but needs a two-step create-then-subscribe and cannot carry a body or abort a POST.
- WebSockets: bidirectional, but heavier and no gain for one-way events.
- Async graph (`astream`): removes the thread hop, but needs async SqliteSaver and async nodes everywhere.

## Consequences
- Cancel flags are per process; a multi-worker deploy needs a shared store. Fine for the local scope.
- A node already running (a terraform plan) finishes before the cancel takes effect.
- History scans checkpoints, so it is O(checkpoints); acceptable at this size.

## Update after merging M7
Stream endpoints take the same per-request lock as the JSON ones (ADR 030), non-blocking: a second stream for a busy request gets an `error` event. Known domain errors (LLM or Terraform timeouts) reuse `map_error` messages; a request that ends crashed (`failed`) emits `error`. Cancel records `as_node="cleanup"` so the thread ends instead of showing `failed`.
