"""validate: run the slots through the strict Pydantic model for the resource type.

Failures are not exceptions here. They become Problems that clarify will turn into
a question ("What should the database be called?"), so the graph never crashes on
a user who simply left something out.
"""

from pydantic import ValidationError

from infrapilot.graph.state import GraphState, Outcome, Problem
from infrapilot.resources import MODELS

# Ask about the most important field first. Unlisted fields go last.
FIELD_PRIORITY = ["environment", "name", "team", "size"]


def _priority(problem: Problem) -> int:
    f = problem["field"]
    return FIELD_PRIORITY.index(f) if f in FIELD_PRIORITY else len(FIELD_PRIORITY)


def to_problems(err: ValidationError) -> list[Problem]:
    problems: list[Problem] = [
        {
            "field": str(e["loc"][0]) if e["loc"] else "",
            "kind": "missing" if e["type"] == "missing" else "invalid",
            "message": e["msg"],
        }
        for e in err.errors()
    ]
    return sorted(problems, key=_priority)  # stable: ties keep Pydantic's order


def validate(state: GraphState) -> GraphState:
    model = MODELS[state["resource_type"]]
    try:
        resource = model.model_validate(state.get("slots", {}))
    except ValidationError as err:
        problems = to_problems(err)
        return {
            "problems": problems,
            "outcome": Outcome.CLARIFY,
            "reason": f"Need a valid {problems[0]['field']}.",
        }
    return {"problems": [], "resource": resource.model_dump(mode="json")}
