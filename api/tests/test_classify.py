import pytest

from infrapilot.graph.classify import AMBIGUOUS, CONFIDENT, classify, make_classify, score
from infrapilot.graph.state import Outcome
from infrapilot.resources import ResourceType


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("I need a Postgres database in staging for payments", ResourceType.POSTGRES),
        ("spin up an RDS instance", ResourceType.POSTGRES),
        ("small DB for the billing team", ResourceType.POSTGRES),
        ("create an S3 bucket for invoices", ResourceType.S3_BUCKET),
        ("we need object storage for logs", ResourceType.S3_BUCKET),
    ],
)
def test_single_type_is_confident(text, expected):
    assert score(text) == (expected, CONFIDENT)


def test_keywords_match_whole_words_only():
    # "dbt" and "buckets" contain keywords as substrings; neither should match.
    assert score("set up dbt for analytics")[0] is None


def test_two_types_is_ambiguous():
    rt, conf = score("a postgres database that exports to an s3 bucket")
    assert conf == AMBIGUOUS
    assert rt is ResourceType.POSTGRES  # 2 postgres hits vs 2 s3 hits: first wins on a tie


def test_unsupported_request_is_rejected_with_reason():
    update = classify({"request": "give me a kubernetes cluster"})
    assert update["resource_type"] is None
    assert update["outcome"] is Outcome.REJECT
    assert "postgres" in update["reason"]


def test_supported_request_sets_no_outcome():
    update = classify({"request": "an s3 bucket please"})
    assert update == {"resource_type": ResourceType.S3_BUCKET, "confidence": CONFIDENT}


class FakeIntent:
    def __init__(self, label: str, confidence: float):
        self.label, self.confidence = label, confidence
        self.seen: list[str] = []

    def predict(self, text: str) -> tuple[str, float]:
        self.seen.append(text)
        return self.label, self.confidence


def test_model_label_with_module_sets_resource_type():
    node = make_classify(FakeIntent("postgres", 0.97))
    assert node({"request": "a db"}) == {"resource_type": ResourceType.POSTGRES, "confidence": 0.97}


def test_model_low_confidence_keeps_type_so_router_can_clarify():
    update = make_classify(FakeIntent("s3_bucket", 0.4))({"request": "storage thing"})
    assert update["resource_type"] is ResourceType.S3_BUCKET
    assert update["confidence"] == 0.4
    assert "outcome" not in update


def test_model_label_without_module_is_rejected_with_specific_reason():
    update = make_classify(FakeIntent("redis", 0.99))({"request": "a redis cache"})
    assert update["resource_type"] is None
    assert update["outcome"] is Outcome.REJECT
    assert "redis" in update["reason"]
    assert "postgres" in update["reason"]  # lists what is supported


def test_model_unsupported_is_rejected():
    update = make_classify(FakeIntent("unsupported", 0.95))({"request": "tell me a joke"})
    assert update["outcome"] is Outcome.REJECT
    assert update["reason"].startswith("Unsupported request.")


def test_model_scores_the_last_answer_first():
    fake = FakeIntent("postgres", 0.95)
    make_classify(fake)({"request": "a thing", "answers": ["a postgres database"]})
    assert fake.seen == ["a postgres database"]


def test_model_ambiguous_label_asks_for_the_type():
    update = make_classify(FakeIntent("ambiguous", 0.99))({"request": "a db and a bucket"})
    assert update["confidence"] == 0.0  # below any threshold, so the router clarifies
    assert update["resource_type"] is not None
    assert "outcome" not in update


def test_graph_clarifies_on_model_ambiguous_label():
    from fakes import FakeLLM, FakeRunner

    from infrapilot.graph.build import build_graph

    graph = build_graph(FakeLLM(), FakeRunner(), 0.7, intent=FakeIntent("ambiguous", 0.99))
    out = graph.invoke({"request": "storage for the data team"})
    assert out["__interrupt__"][0].value["field"] == "resource_type"


def test_no_intent_falls_back_to_keyword_stub():
    assert make_classify(None) is classify


def test_graph_uses_the_injected_intent_classifier():
    from fakes import FakeLLM, FakeRunner

    from infrapilot.graph.build import build_graph

    graph = build_graph(FakeLLM(), FakeRunner(), 0.7, intent=FakeIntent("vm", 0.99))
    out = graph.invoke({"request": "I need a vm"})
    assert out["outcome"] is Outcome.REJECT
    assert "vm" in out["reason"]
