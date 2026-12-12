"""The one seam between InfraPilot and any LLM provider.

Nodes depend on the `LLMClient` protocol, never on LiteLLM directly. Tests pass a
fake that returns canned JSON, so unit tests and CI make no network calls and cost
nothing (ADR 011).
"""

import json
from typing import Any, Protocol

import litellm


class LLMClient(Protocol):
    def complete_json(
        self, *, system: str, user: str, schema: dict[str, Any], schema_name: str
    ) -> dict[str, Any]:
        """Return a JSON object that the provider was asked to shape to `schema`.

        The result is still untrusted: callers must validate it.
        """
        ...


class LiteLLMClient:
    def __init__(self, model: str, timeout_s: float, num_retries: int = 2) -> None:
        self.model = model
        self.timeout_s = timeout_s
        self.num_retries = num_retries

    def complete_json(
        self, *, system: str, user: str, schema: dict[str, Any], schema_name: str
    ) -> dict[str, Any]:
        response = litellm.completion(
            model=self.model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            # Structured output: the provider constrains decoding to this schema.
            response_format={
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": schema},
            },
            temperature=0,
            timeout=self.timeout_s,
            num_retries=self.num_retries,
        )
        content = response.choices[0].message.content
        parsed = json.loads(content)
        if not isinstance(parsed, dict):
            raise ValueError(f"expected a JSON object from {self.model}, got {type(parsed)}")
        return parsed
