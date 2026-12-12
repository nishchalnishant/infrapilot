"""policy_check: the graph-side wrapper around infrapilot.policy.check.

Rebuilds the typed request from state (state holds JSON, policy wants the model),
so policy always sees exactly what validate accepted, whatever the LLM said.
"""

from dataclasses import asdict

from infrapilot.graph.state import GraphState, Outcome
from infrapilot.policy import check
from infrapilot.resources import MODELS


def policy_check(state: GraphState) -> GraphState:
    resource = MODELS[state["resource_type"]].model_validate(state["resource"])
    violations = [asdict(v) for v in check(resource)]
    if violations:
        return {
            "violations": violations,
            "outcome": Outcome.REJECT,
            "reason": " ".join(v["message"] for v in violations),
        }
    return {"violations": []}
