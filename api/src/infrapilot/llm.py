"""The one seam between InfraPilot and any LLM provider.

Nodes depend on the `LLMClient` protocol, never on LiteLLM directly. Tests pass a
fake that returns canned JSON, so unit tests and CI make no network calls and cost
nothing (ADR 011).

`LiteLLMClient` tries an ordered list of models (ADR 028). Per model: a timeout and
retries with exponential backoff + full jitter on transient errors only. When a model
is out of retries, or rejects the request (4xx), the next model gets a turn.
"""

import json
import random
import time
from collections.abc import Callable
from typing import Any, Protocol

import litellm

from infrapilot.reliability import LLMTimeoutError, LLMUnavailableError, retry
from infrapilot.telemetry import provider_of, record_llm_usage


class LLMClient(Protocol):
    def complete_json(
        self, *, system: str, user: str, schema: dict[str, Any], schema_name: str
    ) -> dict[str, Any]:
        """Return a JSON object that the provider was asked to shape to `schema`.

        The result is still untrusted: callers must validate it.
        """
        ...


def is_transient(e: Exception) -> bool:
    """Worth retrying the same model: timeouts, connection drops, 408/429/5xx."""
    if isinstance(e, litellm.Timeout | litellm.APIConnectionError | litellm.RateLimitError):
        return True
    status = getattr(e, "status_code", None)
    return isinstance(status, int) and (status in (408, 429) or status >= 500)


def _is_timeout(e: Exception) -> bool:
    return isinstance(e, litellm.Timeout | TimeoutError)


class LiteLLMClient:
    def __init__(
        self,
        models: str | list[str],
        timeout_s: float,
        num_retries: int = 2,
        *,
        backoff_base_s: float = 0.5,
        backoff_cap_s: float = 8.0,
        sleep: Callable[[float], None] = time.sleep,
        rand: Callable[[], float] = random.random,
    ) -> None:
        self.models = [models] if isinstance(models, str) else list(models)
        if not self.models:
            raise ValueError("at least one model is required")
        self.timeout_s = timeout_s
        self.num_retries = num_retries
        self.backoff_base_s = backoff_base_s
        self.backoff_cap_s = backoff_cap_s
        self._sleep = sleep
        self._rand = rand
        self.last_model: str | None = None  # which model served the most recent call
        self.fallbacks: list[tuple[str, str]] = []  # (failed model, why), across all calls

    def _call(self, model: str, messages: list[dict[str, str]], schema: dict, name: str) -> dict:
        response = litellm.completion(
            model=model,
            messages=messages,
            # Structured output: the provider constrains decoding to this schema.
            response_format={
                "type": "json_schema",
                "json_schema": {"name": name, "schema": schema},
            },
            temperature=0,
            timeout=self.timeout_s,
            # We retry ourselves (with jitter, per model); LiteLLM retrying too would
            # multiply attempts and hide them from the fallback logic.
            num_retries=0,
        )
        usage = getattr(response, "usage", None)
        try:
            cost = litellm.completion_cost(completion_response=response)
        except Exception:  # noqa: BLE001 - unknown model in the price table
            cost = None
        record_llm_usage(
            model=model,
            provider=provider_of(model),
            input_tokens=getattr(usage, "prompt_tokens", 0),
            output_tokens=getattr(usage, "completion_tokens", 0),
            cost_usd=cost,
            fallback_attempt=self.models.index(model),
        )
        parsed = json.loads(response.choices[0].message.content)
        if not isinstance(parsed, dict):
            raise ValueError(f"expected a JSON object from {model}, got {type(parsed)}")
        return parsed

    def complete_json(
        self, *, system: str, user: str, schema: dict[str, Any], schema_name: str
    ) -> dict[str, Any]:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        attempts: list[tuple[str, str]] = []
        last: Exception | None = None
        for model in self.models:
            try:
                out = retry(
                    lambda m=model: self._call(m, messages, schema, schema_name),
                    is_transient=is_transient,
                    retries=self.num_retries,
                    base_s=self.backoff_base_s,
                    cap_s=self.backoff_cap_s,
                    sleep=self._sleep,
                    rand=self._rand,
                )
            except Exception as e:
                last = e
                attempts.append((model, f"{type(e).__name__}"))
                continue  # transient exhausted, 4xx, or bad JSON: try the next model
            self.fallbacks.extend(attempts)
            self.last_model = model
            return out
        self.last_model = None
        exc = LLMTimeoutError if last is not None and _is_timeout(last) else LLMUnavailableError
        raise exc(attempts) from last
