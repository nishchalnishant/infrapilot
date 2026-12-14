"""Keyword stub classifier. Milestone 4 swaps in the fine-tuned model behind the same
signature, so the graph and its tests don't change.
"""

import re

from infrapilot.graph.state import GraphState, Outcome
from infrapilot.intent import IntentClassifier
from infrapilot.resources import ResourceType
from infrapilot.telemetry import span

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
    with span("classifier.predict", **{"infrapilot.classifier": "keyword"}) as s:
        rt, conf = _score(text)
        s.set_attribute("infrapilot.intent_label", rt.value if rt else "unsupported")
        s.set_attribute("infrapilot.intent_confidence", conf)
        return rt, conf


def _score(text: str) -> tuple[ResourceType | None, float]:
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


def make_classify(intent: IntentClassifier | None, threshold: float = 0.7):
    """The classify node: the fine-tuned model if one is loaded, else the keyword stub.

    The model predicts more labels than we have Terraform modules for. A label without a
    module (redis, vm, ...) is a recognised-but-unsupported request: it ends in reject
    with a specific reason, never in a wrong module (ADR 020).
    """
    if intent is None:
        return classify

    def predict(text: str) -> tuple[ResourceType | None, str, float]:
        with span("classifier.predict", **{"infrapilot.classifier": "onnx"}) as s:
            label, conf = intent.predict(text)
            s.set_attribute("infrapilot.intent_label", label)
            s.set_attribute("infrapilot.intent_confidence", conf)
        if label == "ambiguous":
            # Several resources or too vague: report zero confidence so the graph asks which
            # one. The type is a placeholder that the clarifying answer overwrites (ADR 020).
            return next(iter(ResourceType)), label, 0.0
        try:
            return ResourceType(label), label, conf
        except ValueError:
            return None, label, conf

    def classify_with_model(state: GraphState) -> GraphState:
        # Same rule as the stub: a clarifying answer is the best signal, else the request.
        answers = state.get("answers", [])
        rt, label, conf = predict(answers[-1]) if answers else (None, "unsupported", 0.0)
        if rt is None or conf < threshold:
            rt, label, conf = predict(state["request"])
        if rt is None:
            supported = ", ".join(r.value for r in ResourceType)
            known = label != "unsupported"
            reason = (
                f"I recognised a {label} request, but I can't create that yet."
                if known
                else "Unsupported request."
            )
            return {
                "resource_type": None,
                "confidence": conf,
                "outcome": Outcome.REJECT,
                "reason": f"{reason} I can create: {supported}.",
            }
        return {"resource_type": rt, "confidence": conf}

    return classify_with_model
