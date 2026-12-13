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

from infrapilot.reliability import RequestLocks, guarded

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
    status: Literal["needs_answer", "needs_approval", "done", "failed"]
    question: str | None = None
    resource_type: str | None = None
    resource: dict[str, Any] | None = None
    plan: dict[str, Any] | None = None
    violations: list[dict[str, str]] = []
    outcome: str | None = None
    reason: str | None = None
    approval: str | None = None


def make_router(get_graph: GraphFactory) -> APIRouter:
    router = APIRouter(prefix="/requests", tags=["requests"])
    locks = RequestLocks()  # ADR 030

    def config(request_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": request_id}}

    def view(request_id: str) -> RequestView:
        snapshot = get_graph().get_state(config(request_id))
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
            question=pause["question"] if status == "needs_answer" else None,
            resource_type=values.get("resource_type"),
            resource=values.get("resource"),
            plan=values.get("plan"),
            violations=values.get("violations") or [],
            outcome=values.get("outcome"),
            reason=values.get("reason"),
            approval=values.get("approval"),
        )

    def view_or_404(request_id: str) -> RequestView:
        if not get_graph().get_state(config(request_id)).values:
            raise HTTPException(404, "Unknown request id.")
        return view(request_id)

    def resume(request_id: str, expected: str, value: Any) -> RequestView:
        with guarded(locks.get(request_id)):  # check + invoke are one atomic step
            current = view_or_404(request_id)
            if current.status != expected:
                raise HTTPException(409, f"Request is {current.status}, not {expected}.")
            # `None` input = continue from the last checkpoint (crashed node), not a resume.
            get_graph().invoke(
                None if expected == "failed" else Command(resume=value), config(request_id)
            )
            return view(request_id)

    @router.post("", status_code=201)
    def create(body: NewRequest) -> RequestView:
        request_id = str(uuid.uuid4())
        with guarded():
            get_graph().invoke({"request": body.request}, config(request_id))
            return view(request_id)

    @router.get("/{request_id}")
    def get(request_id: str) -> RequestView:
        return view_or_404(request_id)

    @router.post("/{request_id}/answer")
    def answer(request_id: str, body: Answer) -> RequestView:
        return resume(request_id, "needs_answer", body.answer)

    @router.post("/{request_id}/approve")
    def approve(request_id: str, body: Decision) -> RequestView:
        return resume(request_id, "needs_approval", {"approved": body.approved})

    @router.post("/{request_id}/retry")
    def retry(request_id: str) -> RequestView:
        """Continue a request whose node crashed, from its last checkpoint (ADR 031)."""
        return resume(request_id, "failed", None)

    return router
