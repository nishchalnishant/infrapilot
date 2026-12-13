"""Wires the nodes into a LangGraph StateGraph.

classify -> extract_slots -> validate -> policy_check -> render_tfvars -> terraform_plan
  -> await_approval

Low confidence (after classify) and missing/invalid fields (after validate) go to
clarify, which pauses for an answer and loops back. Every node that decides "stop here"
sets `outcome`; routers just read it. The two pauses (clarify, await_approval) need a
checkpointer, because `interrupt()` saves state and returns to the caller.
"""

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from infrapilot.graph.classify import classify
from infrapilot.graph.extract import make_extract_slots
from infrapilot.graph.human import await_approval, clarify
from infrapilot.graph.plan_nodes import make_terraform_plan, render_tfvars
from infrapilot.graph.policy_node import policy_check
from infrapilot.graph.state import GraphState, Outcome
from infrapilot.graph.validate import validate
from infrapilot.llm import LLMClient
from infrapilot.telemetry import TracedLLM, instrument_node
from infrapilot.terraform import PlanRunner


def route_after_classify(state: GraphState, threshold: float) -> str:
    if state.get("resource_type") is None:
        return END
    if state["confidence"] < threshold:
        return "clarify"
    return "extract_slots"


def route_after_validate(state: GraphState) -> str:
    if state.get("outcome") == Outcome.CLARIFY:
        return "clarify"
    return END if state.get("outcome") else "policy_check"


def route_after_clarify(state: GraphState, threshold: float) -> str:
    if state.get("outcome"):  # gave up after MAX_QUESTIONS
        return END
    # The question was about the resource type: classify again with the answer.
    if state.get("resource_type") is None or state["confidence"] < threshold:
        return "classify"
    return "extract_slots"


def route_after_plan(state: GraphState) -> str:
    return END if state.get("outcome") == Outcome.ERROR else "await_approval"


def stop_if_decided(next_node: str):
    """Continue to next_node unless the previous node already set an outcome."""

    def route(state: GraphState) -> str:
        return END if state.get("outcome") else next_node

    return route


def build_graph(
    llm: LLMClient,
    runner: PlanRunner,
    threshold: float,
    checkpointer: BaseCheckpointSaver | None = None,
    work_root: str | None = None,
) -> CompiledStateGraph:
    g = StateGraph(GraphState)
    llm = TracedLLM(llm)  # one llm.complete span per call (ADR 032)

    def add_node(name: str, fn) -> None:
        g.add_node(name, instrument_node(name, fn))  # one node.<name> span each

    add_node("classify", classify)
    add_node("extract_slots", make_extract_slots(llm))
    add_node("validate", validate)
    add_node("policy_check", policy_check)
    add_node("render_tfvars", render_tfvars)
    add_node("terraform_plan", make_terraform_plan(runner, work_root))
    add_node("clarify", clarify)
    add_node("await_approval", await_approval)

    g.add_edge(START, "classify")
    g.add_conditional_edges(
        "classify",
        lambda s: route_after_classify(s, threshold),
        ["extract_slots", "clarify", END],
    )
    g.add_conditional_edges(
        "clarify",
        lambda s: route_after_clarify(s, threshold),
        ["classify", "extract_slots", END],
    )
    g.add_edge("extract_slots", "validate")
    g.add_conditional_edges("validate", route_after_validate, ["clarify", "policy_check", END])
    g.add_conditional_edges(
        "policy_check", stop_if_decided("render_tfvars"), ["render_tfvars", END]
    )
    g.add_edge("render_tfvars", "terraform_plan")
    g.add_conditional_edges("terraform_plan", route_after_plan, ["await_approval", END])
    g.add_edge("await_approval", END)  # M3 adds apply (LocalStack only) after approval
    return g.compile(checkpointer=checkpointer)
