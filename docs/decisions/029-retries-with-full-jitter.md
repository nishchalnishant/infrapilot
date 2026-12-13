# 029. Retries: transient errors only, exponential backoff with full jitter

**Status:** accepted (milestone 7)

## Context
Timeouts, 429s and 5xxs often clear on their own; schema errors and bad requests never do. Retrying everything wastes time and money; retrying nothing fails on blips. Terraform `init` downloads providers and has the same blip problem, `plan` doesn't.

## Decision
- `reliability.retry()` and `backoff_delay()`: `delay = uniform(0, min(cap, base * 2**attempt))` (full jitter). `sleep` and `rand` are injected, so tests assert exact delays and never wait.
- LLM transient set: LiteLLM `Timeout`, `APIConnectionError`, `RateLimitError`, and any status 408/429/5xx. Everything else (400, 401, 404, bad JSON) goes straight to the next model.
- We pass `num_retries=0` to LiteLLM. Its own retry would multiply attempts and hide them from our fallback logic.
- Terraform: only `init` is retried (non-zero exit, not timeout, default 2 retries). A failed `plan` is a real answer about the config; a timeout already burned the full budget.
- No sleep after the last attempt on a model.

## Alternatives
- **No jitter / fixed delay**: clients that failed together retry together and hit a recovering provider in waves.
- **Equal jitter** (half fixed, half random): keeps a minimum wait; full jitter spreads load best and is simpler to explain.
- **`tenacity`**: fine library, but a 15-line function is easier to defend line by line.

## Consequences
- Retrying a non-idempotent call would be dangerous; both retried calls (LLM completion, `init`) are safe to repeat. Don't reuse `retry()` for `apply`.
