"""The two human-in-the-loop nodes: clarify and await_approval.

Both pause the graph with `interrupt()`. LangGraph saves the state to the checkpointer
and returns to the caller; `graph.invoke(Command(resume=value), config)` continues the
same thread later, even from a new process. On resume the node runs again from the
top and `interrupt()` returns the value, so everything before it must be free of side
effects (here it only builds a question).
"""

from typing import Any

from langgraph.types import interrupt

from infrapilot.graph.state import GraphState, Outcome
from infrapilot.resources import MODELS, Environment, Size

# A cap so a confused user (or a model that never extracts the field) can't loop forever.
MAX_QUESTIONS = 3

QUESTIONS = {
    "environment": f"Which environment: {', '.join(e.value for e in Environment)}?",
    "name": "What should it be called? Use lowercase letters, digits and hyphens.",
    "team": "Which team owns it?",
    "size": f"What size: {', '.join(s.value for s in Size)}?",
}
TYPE_QUESTION = f"Which resource do you need: {', '.join(rt.value for rt in MODELS)}?"


def question_for(state: GraphState) -> dict[str, Any]:
    """Deterministic templates, no LLM: questions must name the allowed values exactly."""
    problems = state.get("problems") or []
    if not problems:
        return {"field": "resource_type", "question": TYPE_QUESTION}
    p = problems[0]
    question = QUESTIONS.get(p["field"], f"Please give a value for {p['field']}.")
    if p["kind"] == "invalid":
        question = f"That {p['field']} isn't valid ({p['message']}). {question}"
    return {"field": p["field"], "question": question}


def clarify(state: GraphState) -> GraphState:
    answers = state.get("answers", [])
    if len(answers) >= MAX_QUESTIONS:
        return {"outcome": Outcome.CLARIFY, "reason": f"Gave up after {MAX_QUESTIONS} questions."}
    answer = interrupt({"kind": "clarify", **question_for(state)})
    return {"answers": [*answers, str(answer)], "outcome": None, "reason": None, "problems": []}


def await_approval(state: GraphState) -> GraphState:
    decision = interrupt({"kind": "approval", "resource": state["resource"], "plan": state["plan"]})
    # Fail closed: only {"approved": True} approves. A typo or a bare "yes" rejects.
    approved = isinstance(decision, dict) and decision.get("approved") is True
    return {"approval": "approved" if approved else "rejected"}
