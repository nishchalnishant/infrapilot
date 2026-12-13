"""The one response shape every /requests endpoint (and SSE event) uses."""

from typing import Any, Literal

from langgraph.graph.state import CompiledStateGraph
from pydantic import BaseModel

from infrapilot.telemetry import request_id_to_trace_id


class RequestView(BaseModel):
    id: str
    status: Literal["needs_answer", "needs_approval", "done", "failed"]
    request: str | None = None
    question: str | None = None
    resource_type: str | None = None
    resource: dict[str, Any] | None = None
    plan: dict[str, Any] | None = None
    summary: str | None = None
    cost_usd_month: float | None = None
    violations: list[dict[str, str]] = []
    outcome: str | None = None
    reason: str | None = None
    approval: str | None = None
    # Same value as the OTel trace id (request id without dashes), for the history page.
    trace_id: str = ""


def thread_config(request_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": request_id}}


def build_view(graph: CompiledStateGraph, request_id: str) -> RequestView:
    snapshot = graph.get_state(thread_config(request_id))
    values = snapshot.values
    pause = snapshot.interrupts[0].value if snapshot.interrupts else None
    status = (
        ("failed" if snapshot.next else "done")  # next + no pause = a node crashed
        if pause is None
        else "needs_answer"
        if pause["kind"] == "clarify"
        else "needs_approval"
    )
    return RequestView(
        id=request_id,
        status=status,
        request=values.get("request"),
        question=pause["question"] if status == "needs_answer" else None,
        resource_type=values.get("resource_type"),
        resource=values.get("resource"),
        plan=values.get("plan"),
        summary=values.get("summary"),
        cost_usd_month=values.get("cost_usd_month"),
        violations=values.get("violations") or [],
        outcome=values.get("outcome"),
        reason=values.get("reason"),
        approval=values.get("approval"),
        trace_id=format(request_id_to_trace_id(request_id), "032x"),
    )
