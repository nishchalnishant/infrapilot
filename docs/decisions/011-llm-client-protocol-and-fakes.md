# 011. An LLMClient protocol, with a fake in tests

**Status:** accepted (milestone 2)

## Context
Graph and node tests must be fast, free, deterministic and run in CI with no API keys. We also need to test hostile LLM output (for example `public: true` after a prompt injection), which a real model won't produce on demand.

## Decision
`llm.py` defines `LLMClient`, a `Protocol` with one method, `complete_json(system, user, schema, schema_name) -> dict`. `LiteLLMClient` is the only real implementation. Tests use `tests/fakes.py::FakeLLM`, which returns a canned dict and records every call. `LiteLLMClient` itself is tested by monkeypatching `litellm.completion` and asserting on the kwargs it sends.

## Alternatives
- **Recorded cassettes (VCR-style).** Real responses, but they need a key to record, go stale when prompts change, and can't easily express adversarial outputs.
- **Mocking `litellm.completion` everywhere.** Couples every node test to LiteLLM's response shape.
- **Calling a real cheap model in CI.** Flaky and costs money; that belongs in the eval suite (milestone 5), not unit tests.

## Consequences
- Unit tests prove the wiring and our handling of any output, not the model's quality. Extraction quality is measured by the eval suite.
- The protocol is the seam where milestone 7's fallback client and milestone 6's tracing wrap in.
