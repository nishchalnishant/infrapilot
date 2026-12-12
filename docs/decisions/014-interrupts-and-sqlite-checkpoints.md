# 014. Human pauses with LangGraph interrupts and SQLite checkpoints

**Status:** accepted (milestone 2)

## Context
The graph has to stop twice and wait for a person: to answer a clarifying question, and to approve or reject a plan. The wait can last minutes or days, and a server restart in between must not lose the request (or worse, re-run `terraform plan` and show the approver something different).

## Decision
- `clarify` and `await_approval` call LangGraph's `interrupt(payload)`. The graph saves its state to a checkpointer and returns the payload to the caller; `invoke(Command(resume=value), {"thread_id": ...})` continues the same request. On resume the node runs again from its start, so the code before `interrupt()` only builds the question and has no side effects.
- Checkpoints go to SQLite (`langgraph-checkpoint-sqlite`, one file at `settings.checkpoint_db`), keyed by thread id = request id.
- Questions come from fixed templates that list the allowed values, not from the LLM. After an answer, clarify routes back to `classify` (if the question was about the resource type) or `extract_slots` (which re-reads the request plus all answers). After `MAX_QUESTIONS = 3` it gives up with outcome `clarify`.
- Approval fails closed: only a resume value of exactly `{"approved": True}` approves.
- Checkpoints are msgpack. Our enums are allow-listed in the serializer (`graph/checkpoint.py`), and a test checks that every enum defined in `resources.py` and `state.py` is on the list.
- Apply is not in the graph yet. Milestone 3 adds it after `await_approval`, against LocalStack only.

## Alternatives
- **In-memory checkpointer.** Simplest, used in unit tests, but a restart loses every paused request.
- **Postgres checkpointer.** Needed for several API replicas. One SQLite file is enough for a single local process, needs no service, and swapping it is one constructor, because the graph only sees `BaseCheckpointSaver`.
- **End the run at each question and start a new one with the answer.** No checkpointer needed, but the caller has to carry all state, and nothing guarantees that the approved plan is the one that gets applied.
- **LLM-written questions.** Friendlier, but they can drift from the allowed enum values and cost a call. That can be revisited once evals measure clarification quality.

## Consequences
- `tests/test_graph.py::test_paused_request_survives_a_restart` approves a request from a new graph and a new SQLite connection, and asserts that nothing upstream re-ran (no new LLM call, no second plan).
- Resume values must be truthy: LangGraph treats `Command(resume=None)` or `{}` as "no resume value". The API will always send `{"approved": bool}` or a non-empty answer.
- SQLite allows one writer at a time. That's fine for local use and becomes a bottleneck with several workers, which is the trigger to move to Postgres.
