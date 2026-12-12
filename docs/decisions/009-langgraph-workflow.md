# 009. LangGraph for the request workflow

**Status:** accepted (milestone 2)

## Context
A request moves through about ten steps, two of which pause for a human (clarify, approve) and may resume minutes or days later, possibly after a server restart. Routing is conditional: low classifier confidence goes to clarify, a policy violation ends the run.

## Decision
Use LangGraph's `StateGraph`. State is a `TypedDict` (`graph/state.py`) holding only JSON-serialisable values, so any checkpointer can store it. Each node is a plain function `state -> partial update`, unit-testable without the graph. Nodes that need dependencies (the LLM) are built by factories (`make_extract_slots(llm)`), and `build_graph(llm, threshold, checkpointer)` wires them. Routing functions are pure and tested on their own.

## Alternatives
- **Hand-rolled state machine** (a dict of step functions and a loop). Fewer dependencies and fully transparent, but we'd rebuild interrupts, durable checkpoints keyed by thread id, and resume-from-step ourselves. Those are exactly the hard parts.
- **Temporal / Celery workflows.** Real durability, but a server and worker fleet for a single-user local demo. Too heavy.
- **An LLM agent loop choosing tools.** The step order here is fixed and safety-relevant (policy must always run after extraction). A fixed graph makes that guarantee structural instead of hoping the model calls tools in order.

## Consequences
- The graph is a dependency with a fast-moving API (1.x). Nodes stay plain functions so a swap would only touch `build.py`.
- `interrupt()` re-runs the interrupted node from its start on resume, so nodes before an interrupt must be idempotent.
