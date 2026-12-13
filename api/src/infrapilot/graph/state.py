"""The state every graph node reads from and writes a partial update to.

Everything in here must be JSON-serialisable, because the SQLite checkpointer
persists it between steps (and across server restarts). So slots are stored as
plain dicts of strings/bools, not as Pydantic objects with enums.
"""

from enum import StrEnum
from typing import Any, Literal, TypedDict

from infrapilot.resources import ResourceType


class Outcome(StrEnum):
    """Matches the expected outcomes in the eval suite (CLAUDE.md section 6)."""

    PLAN = "plan"
    CLARIFY = "clarify"
    REJECT = "reject"
    APPLIED = "applied"
    CANCELLED = "cancelled"
    ERROR = "error"  # infrastructure failure (Terraform crashed, timed out), not a user problem


class Problem(TypedDict):
    """A field the strict model rejected. clarify turns the first one into a question."""

    field: str
    kind: Literal["missing", "invalid"]
    message: str


class GraphState(TypedDict, total=False):
    request: str
    # Answers to clarifying questions, in order. extract_slots re-reads all of them.
    answers: list[str]

    resource_type: ResourceType | None
    confidence: float

    # Raw, unvalidated fields from the LLM. Nulls already dropped.
    slots: dict[str, Any]

    # Set by validate: problems if the strict model rejected the slots, else the
    # validated request (defaults filled in) as plain JSON.
    problems: list[Problem]
    resource: dict[str, Any]

    # Set by policy_check: dataclasses.asdict(Violation) for each broken rule.
    violations: list[dict[str, str]]

    # Set by render_tfvars / terraform_plan.
    tfvars: dict[str, Any]
    workdir: str
    plan: dict[str, Any]

    # Set by summarise: plain-English text (LLM, or a deterministic fallback) and the
    # monthly cost from the static price table (None if the type/size isn't priced).
    summary: str
    cost_usd_month: float | None

    # Set by apply, so a re-run of the node never applies twice.
    applied: bool

    # Set by await_approval from the human's decision. Fail closed: anything but an
    # explicit approval is a rejection.
    approval: Literal["approved", "rejected"]

    # None while the run is still going; clarify clears it after an answer.
    outcome: Outcome | None
    reason: str | None
