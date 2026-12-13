# 028. LLM provider fallback: ordered model list

**Status:** accepted (milestone 7)

## Context
One provider outage (or a rate limit) shouldn't fail every request. CLAUDE.md requires a provider fallback and a timeout on every external call.

## Decision
- `settings.llm_models` is an ordered list; default `gemini/gemini-flash-lite-latest`, then `groq/openai/gpt-oss-20b` (cheap, and `litellm.model_cost` lists it as supporting response schemas).
- `LiteLLMClient` tries each model in order. A model is abandoned when it runs out of retries (ADR 029), returns a 4xx (our request or its schema support is the problem, so a retry is pointless but another model may accept it), or returns invalid JSON.
- If every model fails: `LLMUnavailableError` (503), or its subclass `LLMTimeoutError` (504) when the last failure was a timeout.
- The client records `last_model` (who served the most recent call) and `fallbacks` (failed model plus error class). M6 tracing should put `last_model` on the LLM span.
- Fallback is per call, not sticky: the next call tries the preferred model again.

## Alternatives
- **LiteLLM Router / `fallbacks=`**: less code, but retries, jitter and "who served it" become opaque and harder to test or explain.
- **Sticky circuit breaker** (skip a failing provider for N seconds): saves latency during a long outage. Worth adding once there's traffic; today a dead primary costs up to `timeout x (retries+1)` per call.
- **Different models for different nodes**: unneeded; only `extract_slots` uses the LLM now.

## Consequences
- Models differ in how well they follow the schema, so the answer is still untrusted and validated by the graph either way.
- Worst-case latency per call is (models) x (retries+1) x timeout plus backoff; with defaults that is about 2 x 3 x 20s. Tune `llm_timeout_s` and `llm_num_retries` if that's too long for the UI.
