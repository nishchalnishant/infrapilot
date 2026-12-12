"""The state every graph node reads from and writes a partial update to.

Everything in here must be JSON-serialisable, because the SQLite checkpointer
persists it between steps (and across server restarts). So slots are stored as
plain dicts of strings/bools, not as Pydantic objects with enums.
"""

from enum import StrEnum
from typing import Any, TypedDict

from infrapilot.resources import ResourceType


class Outcome(StrEnum):
    """Matches the expected outcomes in the eval suite (CLAUDE.md section 6)."""

    PLAN = "plan"
    CLARIFY = "clarify"
    REJECT = "reject"


class GraphState(TypedDict, total=False):
    request: str
    # Answers to clarifying questions, in order. extract_slots re-reads all of them.
    answers: list[str]

    resource_type: ResourceType | None
    confidence: float

    # Raw, unvalidated fields from the LLM. Nulls already dropped.
    slots: dict[str, Any]

    outcome: Outcome
    reason: str
