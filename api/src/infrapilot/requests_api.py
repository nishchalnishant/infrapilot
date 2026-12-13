"""HTTP endpoints for the request workflow (ADR 015).

One infra request = one LangGraph thread; the request id *is* the thread id, so the
SQLite checkpointer is the only store. Every endpoint returns the same `RequestView`:
paused for an answer, paused for approval, or done.

Plain JSON for now. Milestone 3 streams node events over SSE.
"""

import uuid
from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from infrapilot.telemetry import request_id_to_trace_id, request_span

GraphFactory = Callable[[], CompiledStateGraph]


class NewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request: str = Field(min_length=1, max_length=2000)


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Never empty: LangGraph treats a falsy resume value as "no resume" (ADR 014).
    answer: str = Field(min_length=1, max_length=500)

    @field_validator("answer")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("answer must not be blank")
        return v.strip()


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # StrictBool: "yes" or "true" is a 422, not a silent rejection.
    approved: StrictBool


class RequestView(BaseModel):
    id: str
    status: Literal["needs_answer", "needs_approval", "done"]
    question: str | None = None
    resource_type: str | None = None
    resource: dict[str, Any] | None = None
    plan: dict[str, Any] | None = None
    violations: list[dict[str, str]] = []
    outcome: str | None = None
    reason: str | None = None
    approval: str | None = None
    # Same value as the OTel trace id (request id without dashes), for the history page.
    trace_id: str = ""


def make_router(get_graph: GraphFactory) -> APIRouter:
    router = APIRouter(prefix="/requests", tags=["requests"])

    def config(request_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": request_id}}

    def view(request_id: str) -> RequestView:
        snapshot = get_graph().get_state(config(request_id))
        values = snapshot.values
        pause = snapshot.interrupts[0].value if snapshot.interrupts else None
        status = (
            "done"
            if pause is None
            else "needs_answer"
            if pause["kind"] == "clarify"
            else "needs_approval"
        )
        return RequestView(
            id=request_id,
            status=status,
            question=pause["question"] if status == "needs_answer" else None,
            resource_type=values.get("resource_type"),
            resource=values.get("resource"),
            plan=values.get("plan"),
            violations=values.get("violations") or [],
            outcome=values.get("outcome"),
            reason=values.get("reason"),
            approval=values.get("approval"),
            trace_id=format(request_id_to_trace_id(request_id), "032x"),
        )

    def traced_view(request_id: str, sp) -> RequestView:
        v = view(request_id)
        sp.set_attribute("infrapilot.status", v.status)
        if v.outcome:
            sp.set_attribute("infrapilot.outcome", v.outcome)
        if v.outcome in ("error", "reject") and v.reason:
            sp.set_attribute("infrapilot.failure_reason", f"{v.outcome}: {v.reason}"[:120])
        return v

    def view_or_404(request_id: str) -> RequestView:
        if not get_graph().get_state(config(request_id)).values:
            raise HTTPException(404, "Unknown request id.")
        return view(request_id)

    def resume(request_id: str, expected: str, value: Any) -> RequestView:
        current = view_or_404(request_id)
        if current.status != expected:
            raise HTTPException(409, f"Request is {current.status}, not {expected}.")
        with request_span(request_id, f"request.{expected}") as sp:
            get_graph().invoke(Command(resume=value), config(request_id))
            return traced_view(request_id, sp)

    @router.post("", status_code=201)
    def create(body: NewRequest) -> RequestView:
        request_id = str(uuid.uuid4())
        with request_span(request_id, "request.create") as sp:
            get_graph().invoke({"request": body.request}, config(request_id))
            return traced_view(request_id, sp)

    @router.get("/{request_id}")
    def get(request_id: str) -> RequestView:
        return view_or_404(request_id)

    @router.post("/{request_id}/answer")
    def answer(request_id: str, body: Answer) -> RequestView:
        return resume(request_id, "needs_answer", body.answer)

    @router.post("/{request_id}/approve")
    def approve(request_id: str, body: Decision) -> RequestView:
        return resume(request_id, "needs_approval", {"approved": body.approved})

    return router
