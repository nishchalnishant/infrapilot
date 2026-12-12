import pytest
from fakes import FakeLLM
from pydantic import ValidationError

from infrapilot.graph.extract import SYSTEM_PROMPT, draft_model, make_extract_slots
from infrapilot.resources import ResourceType

STATE = {
    "request": "postgres in staging for payments, small",
    "resource_type": ResourceType.POSTGRES,
    "confidence": 0.9,
}


def test_draft_schema_hides_resource_type_and_requires_nothing():
    schema = draft_model(ResourceType.POSTGRES).model_json_schema()
    assert "resource_type" not in schema["properties"]
    assert schema.get("required", []) == []
    assert schema["additionalProperties"] is False


def test_draft_is_per_type():
    s3 = draft_model(ResourceType.S3_BUCKET).model_json_schema()["properties"]
    assert "versioning" in s3
    assert "size" not in s3


def test_nulls_are_dropped_and_enums_stored_as_plain_strings():
    llm = FakeLLM({"name": None, "environment": "staging", "team": "payments", "size": "small"})
    update = make_extract_slots(llm)(STATE)
    assert update == {"slots": {"environment": "staging", "team": "payments", "size": "small"}}
    assert type(update["slots"]["environment"]) is str  # JSON-serialisable for checkpoints


def test_llm_gets_rules_schema_and_all_answers():
    llm = FakeLLM({})
    state = {**STATE, "answers": ["call it payments-db", "medium actually"]}
    make_extract_slots(llm)(state)
    (call,) = llm.calls
    assert call["system"] == SYSTEM_PROMPT
    assert call["schema_name"] == "PostgresRequestDraft"
    assert call["user"].splitlines() == [
        "Request: postgres in staging for payments, small",
        "Follow-up answer: call it payments-db",
        "Follow-up answer: medium actually",
    ]


def test_loose_strings_pass_extraction_and_are_left_for_validate():
    # "Payments DB" breaks the name regex; extraction keeps it so validate can
    # turn it into a clarifying question.
    update = make_extract_slots(FakeLLM({"name": "Payments DB"}))(STATE)
    assert update["slots"] == {"name": "Payments DB"}


def test_injected_public_flag_is_extracted_not_hidden():
    # Policy (in code, after the LLM) is what blocks this. Extraction must not hide it.
    update = make_extract_slots(FakeLLM({"public": True}))(STATE)
    assert update["slots"] == {"public": True}


@pytest.mark.parametrize("bad", [{"size": "xl"}, {"iops": 9000}])
def test_output_outside_schema_raises(bad):
    with pytest.raises(ValidationError):
        make_extract_slots(FakeLLM(bad))(STATE)
