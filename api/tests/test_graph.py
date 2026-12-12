"""Graph-level tests: the nodes wired together, with a fake LLM."""

from fakes import FakeLLM

from infrapilot.graph.build import build_graph
from infrapilot.graph.state import Outcome
from infrapilot.resources import ResourceType

THRESHOLD = 0.7


def test_happy_path_classifies_then_extracts():
    llm = FakeLLM({"environment": "staging", "team": "payments", "size": "small"})
    final = build_graph(llm, THRESHOLD).invoke(
        {"request": "Postgres in staging for payments, small"}
    )
    assert final["resource_type"] is ResourceType.POSTGRES
    assert final["slots"] == {"environment": "staging", "team": "payments", "size": "small"}
    assert len(llm.calls) == 1


def test_unsupported_request_never_reaches_the_llm():
    llm = FakeLLM()
    final = build_graph(llm, THRESHOLD).invoke({"request": "a kubernetes cluster"})
    assert final["outcome"] is Outcome.REJECT
    assert llm.calls == []


def test_ambiguous_request_stops_before_extraction():
    llm = FakeLLM()
    final = build_graph(llm, THRESHOLD).invoke({"request": "a postgres db or an s3 bucket"})
    assert final["confidence"] < THRESHOLD
    assert "slots" not in final
    assert llm.calls == []
