"""Durable checkpoints in SQLite, so a paused request survives a server restart."""

import sqlite3
from pathlib import Path

from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.checkpoint.sqlite import SqliteSaver

from infrapilot.graph.state import Outcome
from infrapilot.resources import Environment, Region, ResourceType, Size

# Checkpoints are msgpack. LangGraph only rebuilds custom classes listed here (anything
# else will be refused in a future version), so a tampered checkpoint can't make us
# import arbitrary code. Every enum that can sit in GraphState goes in this list.
STATE_TYPES = (Outcome, ResourceType, Environment, Size, Region)


def serializer() -> JsonPlusSerializer:
    return JsonPlusSerializer(
        allowed_msgpack_modules=[(t.__module__, t.__name__) for t in STATE_TYPES]
    )


def open_checkpointer(path: str | Path) -> SqliteSaver:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # FastAPI runs sync endpoints in a thread pool; SqliteSaver serialises access itself.
    conn = sqlite3.connect(path, check_same_thread=False)
    saver = SqliteSaver(conn, serde=serializer())
    saver.setup()
    return saver
