from typing import Any


class FakeLLM:
    """Returns canned JSON and records every call. Satisfies llm.LLMClient.

    Pass a list to answer successive calls in turn (the last one repeats), e.g. a
    first extraction missing a field and a second one after the clarifying answer.
    """

    def __init__(self, response: dict[str, Any] | list[dict[str, Any]] | None = None) -> None:
        self.responses = response if isinstance(response, list) else [response or {}]
        self.calls: list[dict[str, Any]] = []

    def complete_json(
        self, *, system: str, user: str, schema: dict[str, Any], schema_name: str
    ) -> dict[str, Any]:
        self.calls.append(
            {"system": system, "user": user, "schema": schema, "schema_name": schema_name}
        )
        return self.responses[min(len(self.calls), len(self.responses)) - 1]


class FakeRunner:
    """Returns a canned PlanSummary (or raises) and records calls. Satisfies PlanRunner."""

    def __init__(
        self, summary=None, error: Exception | None = None, apply_error: Exception | None = None
    ) -> None:
        from infrapilot.terraform import PlanSummary

        self.summary = summary or PlanSummary(1, 0, 0, [])
        self.error = error
        self.apply_error = apply_error
        self.apply_calls: list[dict[str, Any]] = []
        self.calls: list[dict[str, Any]] = []

    def plan(self, stack, tfvars, workdir):
        self.calls.append({"stack": stack, "tfvars": tfvars, "workdir": workdir})
        if self.error:
            raise self.error
        return self.summary

    def apply(self, stack, workdir):
        self.apply_calls.append({"stack": stack, "workdir": workdir})
        if self.apply_error:
            raise self.apply_error
        return "Apply complete!"
