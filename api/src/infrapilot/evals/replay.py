"""Offline stand-ins: an LLM that replays a recorded extraction and a plan runner that
returns a fixed summary. With these the eval exercises classify, validate, policy and
routing deterministically, with no key, no network and no Terraform.

What offline mode does NOT test: whether a real model extracts the right fields. That is
`--mode live`.
"""

from pathlib import Path
from typing import Any

from infrapilot.terraform import PlanSummary


class ReplayLLM:
    """Satisfies llm.LLMClient. Returns the same recorded extraction for every call."""

    def __init__(self, extraction: dict[str, Any]) -> None:
        self.extraction = extraction
        self.calls = 0

    def complete_json(
        self, *, system: str, user: str, schema: dict[str, Any], schema_name: str
    ) -> dict[str, Any]:
        self.calls += 1
        # The draft model forbids unknown fields; a recorded extraction that has one is a
        # broken case, and the graph surfaces it as an error.
        out = dict(self.extraction)
        # Cases record tags as the strict dict; the draft schema asks for key/value pairs.
        if isinstance(out.get("tags"), dict):
            out["tags"] = [{"key": k, "value": v} for k, v in out["tags"].items()]
        return out


class FakePlanRunner:
    """Satisfies terraform.PlanRunner. One resource to add, nothing written to disk."""

    def plan(self, stack: str, tfvars: dict[str, Any], workdir: Path) -> PlanSummary:
        return PlanSummary(
            1, 0, 0, [{"address": f"module.{stack}", "type": stack, "actions": ["create"]}]
        )
