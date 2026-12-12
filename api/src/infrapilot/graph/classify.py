"""Keyword stub classifier. Milestone 4 swaps in the fine-tuned model behind the same
signature, so the graph and its tests don't change.
"""

import re

from infrapilot.graph.state import GraphState, Outcome
from infrapilot.resources import ResourceType

KEYWORDS: dict[ResourceType, tuple[str, ...]] = {
    ResourceType.POSTGRES: ("postgres", "postgresql", "psql", "rds", "database", "db"),
    ResourceType.S3_BUCKET: ("s3", "bucket", "object storage", "blob storage"),
}

# Fixed scores, not probabilities. They only need to land on the right side of the
# threshold: one type matched is confident; several types matched is ambiguous.
CONFIDENT = 0.9
AMBIGUOUS = 0.5

_PATTERNS = {
    rt: re.compile(r"\b(" + "|".join(re.escape(k) for k in kws) + r")\b")
    for rt, kws in KEYWORDS.items()
}


def score(text: str) -> tuple[ResourceType | None, float]:
    lowered = text.lower()
    hits = {rt: len(p.findall(lowered)) for rt, p in _PATTERNS.items()}
    matched = {rt: n for rt, n in hits.items() if n}
    if not matched:
        return None, 0.0
    best = max(matched, key=lambda rt: matched[rt])
    return best, CONFIDENT if len(matched) == 1 else AMBIGUOUS


def classify(state: GraphState) -> GraphState:
    # After "which resource did you mean?", the answer is the best signal: the original
    # request is ambiguous by definition, so re-scoring it would just loop.
    answers = state.get("answers", [])
    resource_type, confidence = score(answers[-1]) if answers else (None, 0.0)
    if confidence < CONFIDENT:
        resource_type, confidence = score(state["request"])
    if resource_type is None:
        supported = ", ".join(rt.value for rt in ResourceType)
        return {
            "resource_type": None,
            "confidence": confidence,
            "outcome": Outcome.REJECT,
            "reason": f"Unsupported request. I can create: {supported}.",
        }
    # Low confidence is not an outcome: the router compares it to the configured
    # threshold and sends the run to clarify.
    return {"resource_type": resource_type, "confidence": confidence}
