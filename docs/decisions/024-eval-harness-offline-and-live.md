# 024. Eval harness: offline replay by default, live on demand

**Status:** accepted (milestone 5)

## Context
Evals must gate every push in CI, but CI has no LLM key and a live model is slow, paid and non-deterministic. We still want one set of cases for both.

## Decision
One runner (`python -m infrapilot.evals.run`, `make eval`) with two modes. Offline (default, CI): a `ReplayLLM` returns each case's `recorded_extraction` and a `FakePlanRunner` returns a canned plan, so classify, validate, policy and routing run for real against the real graph from `build_graph()`, deterministically. Live: the real `LiteLLMClient`; exits 0 with a message when no provider key is set, and its gate result is printed but does not fail the exit code (model noise should not break unrelated pushes). The runner only uses the graph's public behaviour (interrupt payloads, `outcome`, `resource_type`, `slots`), so other milestones can change nodes without touching it.

## Alternatives
- **Record/replay of HTTP (VCR style):** also deterministic, but cassettes break whenever prompts change and hide what the extractor is doing.
- **Live only:** tests the real extractor but needs a key and makes CI flaky and paid.
- **Mock the whole graph:** fast, but then nothing real is evaluated.

## Consequences
- Offline mode does not measure extraction quality, only everything around it; `recorded_extraction` is what a correct extractor would return, so extraction accuracy needs live runs.
- Cases must be kept in step with the graph's behaviour: a changed policy rule shows up as a failing case, which is the point.
