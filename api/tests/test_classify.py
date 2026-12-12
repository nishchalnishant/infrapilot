import pytest

from infrapilot.graph.classify import AMBIGUOUS, CONFIDENT, classify, score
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
