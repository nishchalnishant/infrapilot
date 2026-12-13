"""HTTP endpoints for the request workflow (ADR 015).

One infra request = one LangGraph thread; the request id *is* the thread id, so the
SQLite checkpointer is the only store. Every endpoint returns the same `RequestView`:
paused for an answer, paused for approval, or done.

Plain JSON here; the SSE variants live in stream_api.py (ADR 017).
"""

import uuid
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator

from infrapilot.reliability import RequestLocks, guarded
from infrapilot.request_view import RequestView, build_view, thread_config
from infrapilot.stream_api import register_stream_routes
from infrapilot.telemetry import annotate_view, request_span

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


def make_router(get_graph: GraphFactory) -> APIRouter:
    router = APIRouter(prefix="/requests", tags=["requests"])
    locks = RequestLocks()  # ADR 030

    def config(request_id: str) -> dict[str, Any]:
        return thread_config(request_id)

    def view(request_id: str) -> RequestView:
        return build_view(get_graph(), request_id)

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
            with request_span(request_id, f"request.{expected}") as sp:
                get_graph().invoke(
                    None if expected == "failed" else Command(resume=value), config(request_id)
                )
                v = view(request_id)
                annotate_view(sp, v)
            return v

    @router.post("", status_code=201)
    def create(body: NewRequest) -> RequestView:
        request_id = str(uuid.uuid4())  # fixed before invoking: a crash leaves a retryable id
        with guarded():
            with request_span(request_id, "request.create") as sp:
                get_graph().invoke({"request": body.request}, config(request_id))
                v = view(request_id)
                annotate_view(sp, v)
            return v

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

    register_stream_routes(router, get_graph, locks)
    return router
