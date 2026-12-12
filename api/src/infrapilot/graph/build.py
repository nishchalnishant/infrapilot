"""Wires the nodes into a LangGraph StateGraph.

classify -> extract_slots -> validate -> policy_check -> render_tfvars -> terraform_plan

Every node that can decide "stop here" sets `outcome`; routers just read it. Low
confidence and validation problems end the run for now; step 4 routes them to the
clarify interrupt, and adds await_approval after terraform_plan.
"""

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from infrapilot.graph.classify import classify
from infrapilot.graph.extract import make_extract_slots
from infrapilot.graph.plan_nodes import make_terraform_plan, render_tfvars
from infrapilot.graph.policy_node import policy_check
from infrapilot.graph.state import GraphState
from infrapilot.graph.validate import validate
from infrapilot.llm import LLMClient
from infrapilot.terraform import PlanRunner


def route_after_classify(state: GraphState, threshold: float) -> str:
    if state.get("resource_type") is None:
        return END
    if state["confidence"] < threshold:
        return END  # step 4: "clarify"
    return "extract_slots"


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
    g.add_node("classify", classify)
    g.add_node("extract_slots", make_extract_slots(llm))
    g.add_node("validate", validate)
    g.add_node("policy_check", policy_check)
    g.add_node("render_tfvars", render_tfvars)
    g.add_node("terraform_plan", make_terraform_plan(runner, work_root))

    g.add_edge(START, "classify")
    g.add_conditional_edges(
        "classify",
        lambda s: route_after_classify(s, threshold),
        ["extract_slots", END],
    )
    g.add_edge("extract_slots", "validate")
    g.add_conditional_edges("validate", stop_if_decided("policy_check"), ["policy_check", END])
    g.add_conditional_edges(
        "policy_check", stop_if_decided("render_tfvars"), ["render_tfvars", END]
    )
    g.add_edge("render_tfvars", "terraform_plan")
    g.add_edge("terraform_plan", END)  # step 4: "await_approval"
    return g.compile(checkpointer=checkpointer)
