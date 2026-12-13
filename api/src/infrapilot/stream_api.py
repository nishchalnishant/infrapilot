"""SSE variants of the request endpoints, cancel, and the history list (ADR 017).

Events (all carry the request id): node_started, node_finished, question, plan_ready,
done, error. `node_finished` names the node only, never the full state. The graph is
sync, so each step of `graph.stream` runs in a worker thread and the async generator
checks for a client disconnect or a cancel flag between nodes.
"""

import contextlib
import json
import threading
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any

import anyio
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

from infrapilot.graph.apply import remove_workdir
from infrapilot.graph.state import Outcome
from infrapilot.reliability import RequestLocks, map_error
from infrapilot.request_view import RequestView, build_view, thread_config
from infrapilot.telemetry import annotate_view, request_span

GraphFactory = Callable[[], CompiledStateGraph]
HISTORY_LIMIT = 50

# Request ids with a stream currently running -> their cancel flag (in-process only).
_active: dict[str, threading.Event] = {}


def frame(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


def cancel_thread(graph: CompiledStateGraph, request_id: str) -> None:
    """Durable cancel: record the outcome, end the thread, delete its workdir."""
    cfg = thread_config(request_id)
    values = graph.get_state(cfg).values
    graph.update_state(
        cfg,
        {"outcome": Outcome.CANCELLED, "reason": "Cancelled by the user."},
        as_node="cleanup",
    )
    if values.get("workdir"):
        remove_workdir(Path(values["workdir"]))


def _steps(graph: CompiledStateGraph, request_id: str, payload: Any) -> Iterator[tuple[str, str]]:
    """Yield ('node_started'|'node_finished', node) from the graph's own stream."""
    for mode, chunk in graph.stream(
        payload, thread_config(request_id), stream_mode=["tasks", "updates"]
    ):
        if mode == "tasks" and "result" not in chunk and "error" not in chunk:
            yield "node_started", chunk["name"]
        elif mode == "updates":
            for node in chunk:
                if not node.startswith("__"):
                    yield "node_finished", node


async def event_stream(
    http: Request,
    graph: CompiledStateGraph,
    request_id: str,
    payload: Any,
    lock: "threading.Lock | None" = None,
) -> AsyncIterator[str]:
    """One request span around the whole stream; worker threads inherit it (ADR 035)."""
    with request_span(request_id, "request.stream") as sp:
        async for chunk in _event_stream(http, graph, request_id, payload, lock):
            yield chunk
        with contextlib.suppress(Exception):  # tracing never breaks the stream
            annotate_view(sp, build_view(graph, request_id))


async def _event_stream(
    http: Request,
    graph: CompiledStateGraph,
    request_id: str,
    payload: Any,
    lock: "threading.Lock | None" = None,
) -> AsyncIterator[str]:
    if lock is not None and not lock.acquire(blocking=False):  # ADR 030: one run per request
        yield frame("error", {"id": request_id, "message": "Request is already running."})
        return
    cancel = _active.setdefault(request_id, threading.Event())
    steps = _steps(graph, request_id, payload)
    done = object()
    cancelled = False
    try:
        while True:
            if cancel.is_set() or await http.is_disconnected():
                cancelled = True
                break
            step = await anyio.to_thread.run_sync(next, steps, done)
            if step is done:
                break
            kind, node = step  # type: ignore[misc]
            yield frame(kind, {"id": request_id, "node": node})
        if cancelled:
            steps.close()
            await anyio.to_thread.run_sync(cancel_thread, graph, request_id)
            view = await anyio.to_thread.run_sync(build_view, graph, request_id)
            yield frame("done", view.model_dump())
            return
        view = await anyio.to_thread.run_sync(build_view, graph, request_id)
        if view.status == "failed":  # a node crashed; retry continues from the checkpoint
            yield frame("error", {"id": request_id, "message": "The request failed."})
            return
        name = {"needs_answer": "question", "needs_approval": "plan_ready", "done": "done"}
        yield frame(name[view.status], view.model_dump())
    except Exception as e:  # never leak internals into the stream
        mapped = map_error(e)  # known domain errors get their clear message
        message = str(mapped.detail) if mapped else "The request failed."
        yield frame("error", {"id": request_id, "message": message})
    finally:
        _active.pop(request_id, None)
        if lock is not None:
            lock.release()


def _sse(gen: AsyncIterator[str]) -> StreamingResponse:
    return StreamingResponse(
        gen, media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )


def history(graph: CompiledStateGraph) -> list[RequestView]:
    seen: list[str] = []
    for tup in graph.checkpointer.list(None):  # type: ignore[union-attr]
        tid = tup.config["configurable"]["thread_id"]
        if tid not in seen:
            seen.append(tid)
        if len(seen) >= HISTORY_LIMIT:
            break
    return [build_view(graph, tid) for tid in seen]


def register_stream_routes(router: APIRouter, get_graph: GraphFactory, locks: RequestLocks) -> None:
    def current(request_id: str, expected: str) -> None:
        graph = get_graph()
        if not graph.get_state(thread_config(request_id)).values:
            raise HTTPException(404, "Unknown request id.")
        status = build_view(graph, request_id).status
        if status != expected:
            raise HTTPException(409, f"Request is {status}, not {expected}.")

    from infrapilot.requests_api import Answer, Decision, NewRequest

    @router.get("")
    def list_requests() -> list[RequestView]:
        return history(get_graph())

    @router.post("/stream")
    def create_stream(body: NewRequest, http: Request) -> StreamingResponse:
        request_id = str(uuid.uuid4())
        return _sse(
            event_stream(
                http, get_graph(), request_id, {"request": body.request}, locks.get(request_id)
            )
        )

    @router.post("/{request_id}/answer/stream")
    def answer_stream(request_id: str, body: Answer, http: Request) -> StreamingResponse:
        current(request_id, "needs_answer")
        return _sse(
            event_stream(
                http, get_graph(), request_id, Command(resume=body.answer), locks.get(request_id)
            )
        )

    @router.post("/{request_id}/approve/stream")
    def approve_stream(request_id: str, body: Decision, http: Request) -> StreamingResponse:
        current(request_id, "needs_approval")
        resume = Command(resume={"approved": body.approved})
        return _sse(event_stream(http, get_graph(), request_id, resume, locks.get(request_id)))

    @router.post("/{request_id}/cancel")
    def cancel(request_id: str) -> RequestView:
        graph = get_graph()
        if not graph.get_state(thread_config(request_id)).values:
            raise HTTPException(404, "Unknown request id.")
        if request_id in _active:
            _active[request_id].set()  # the running stream records the cancel itself
        elif build_view(graph, request_id).status == "done":
            raise HTTPException(409, "Request is already finished.")
        else:
            cancel_thread(graph, request_id)
        return build_view(graph, request_id)
