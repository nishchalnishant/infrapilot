"""Wires the nodes into a LangGraph StateGraph.

Milestone 2, step 2: classify -> extract_slots. Ambiguous requests stop at END
until the clarify node lands in step 3.
"""

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from infrapilot.graph.classify import classify
from infrapilot.graph.extract import make_extract_slots
from infrapilot.graph.state import GraphState
from infrapilot.llm import LLMClient


def route_after_classify(state: GraphState, threshold: float) -> str:
    if state.get("resource_type") is None:
        return END
    if state["confidence"] < threshold:
        return END  # step 3: "clarify"
    return "extract_slots"


def build_graph(
    llm: LLMClient,
    threshold: float,
    checkpointer: BaseCheckpointSaver | None = None,
) -> CompiledStateGraph:
    g = StateGraph(GraphState)
    g.add_node("classify", classify)
    g.add_node("extract_slots", make_extract_slots(llm))

    g.add_edge(START, "classify")
    g.add_conditional_edges(
        "classify",
        lambda s: route_after_classify(s, threshold),
        ["extract_slots", END],
    )
    g.add_edge("extract_slots", END)
    return g.compile(checkpointer=checkpointer)
