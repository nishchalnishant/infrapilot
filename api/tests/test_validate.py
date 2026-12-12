from infrapilot.graph.state import Outcome
from infrapilot.graph.validate import validate
from infrapilot.resources import ResourceType

PG = ResourceType.POSTGRES


def run(slots, rt=PG):
    return validate({"request": "x", "resource_type": rt, "slots": slots})


def test_valid_slots_fill_defaults_and_set_no_outcome():
    out = run({"name": "payments-db", "environment": "dev", "team": "payments", "size": "small"})
    assert out["problems"] == []
    assert out["resource"]["region"] == "us-east-1"
    assert out["resource"]["public"] is False
    assert "outcome" not in out


def test_missing_fields_become_problems_in_priority_order():
    out = run({"team": "payments"})
    assert out["outcome"] is Outcome.CLARIFY
    fields = [p["field"] for p in out["problems"]]
    assert fields == ["environment", "name", "size"]
    assert all(p["kind"] == "missing" for p in out["problems"])
    assert "environment" in out["reason"]


def test_invalid_value_is_kind_invalid():
    out = run({"name": "Payments DB", "environment": "dev", "team": "payments", "size": "small"})
    assert out["problems"] == [
        {"field": "name", "kind": "invalid", "message": out["problems"][0]["message"]}
    ]


def test_unknown_field_is_a_problem_not_dropped():
    out = run(
        {
            "name": "payments-db",
            "environment": "dev",
            "team": "payments",
            "size": "small",
            "iops": 9,
        }
    )
    assert [p["field"] for p in out["problems"]] == ["iops"]
