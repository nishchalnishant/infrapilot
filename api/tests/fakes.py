from typing import Any


class FakeLLM:
    """Returns canned JSON and records every call. Satisfies llm.LLMClient."""

    def __init__(self, response: dict[str, Any] | None = None) -> None:
        self.response = response or {}
        self.calls: list[dict[str, Any]] = []

    def complete_json(
        self, *, system: str, user: str, schema: dict[str, Any], schema_name: str
    ) -> dict[str, Any]:
        self.calls.append(
            {"system": system, "user": user, "schema": schema, "schema_name": schema_name}
        )
        return self.response


class FakeRunner:
    """Returns a canned PlanSummary (or raises) and records calls. Satisfies PlanRunner."""

    def __init__(self, summary=None, error: Exception | None = None) -> None:
        from infrapilot.terraform import PlanSummary

        self.summary = summary or PlanSummary(1, 0, 0, [])
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def plan(self, stack, tfvars, workdir):
        self.calls.append({"stack": stack, "tfvars": tfvars, "workdir": workdir})
        if self.error:
            raise self.error
        return self.summary
