"""Contract tests for the resource models: what the LLM may and may not hand us."""

import pytest
from pydantic import ValidationError

from infrapilot.resources import (
    MODELS,
    PostgresRequest,
    Region,
    ResourceType,
    S3BucketRequest,
)

PG = {"name": "payments-db", "environment": "staging", "team": "payments", "size": "small"}
S3 = {"name": "invoices", "environment": "dev", "team": "billing"}


def test_postgres_minimal_payload_gets_safe_defaults():
    pg = PostgresRequest(**PG)
    assert pg.resource_type is ResourceType.POSTGRES
    assert pg.region is Region.US_EAST_1
    assert pg.public is False
    assert pg.engine_version == "16"
    assert pg.tags == {}


def test_s3_minimal_payload():
    b = S3BucketRequest(**S3)
    assert b.resource_type is ResourceType.S3_BUCKET
    assert b.versioning is False


def test_models_registry_covers_every_resource_type():
    assert set(MODELS) == set(ResourceType)


@pytest.mark.parametrize("missing", ["name", "environment", "team", "size"])
def test_postgres_required_fields(missing):
    payload = {k: v for k, v in PG.items() if k != missing}
    with pytest.raises(ValidationError) as exc:
        PostgresRequest(**payload)
    assert exc.value.errors()[0]["loc"] == (missing,)


def test_unknown_field_is_rejected_not_dropped():
    with pytest.raises(ValidationError, match="iops"):
        PostgresRequest(**PG, iops=9000)


def test_s3_rejects_postgres_only_field():
    with pytest.raises(ValidationError, match="size"):
        S3BucketRequest(**S3, size="small")


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("size", "xl"),
        ("environment", "production"),
        ("region", "us-west-2"),
        ("engine_version", "9.6"),
        ("name", "Payments_DB"),
        ("name", "db"),
        ("name", "1db"),
        ("team", "Payments Team"),
    ],
)
def test_out_of_contract_values_are_rejected(field, value):
    with pytest.raises(ValidationError):
        PostgresRequest(**{**PG, field: value})


def test_public_request_is_representable_so_policy_can_reject_it():
    assert PostgresRequest(**PG, public=True).public is True


def test_bad_tag_key_is_rejected():
    with pytest.raises(ValidationError):
        PostgresRequest(**PG, tags={"Cost Center": "42"})


def test_validated_request_is_immutable():
    pg = PostgresRequest(**PG)
    with pytest.raises(ValidationError):
        pg.public = True  # type: ignore[misc]


def test_resource_type_cannot_be_overridden():
    with pytest.raises(ValidationError):
        PostgresRequest(**PG, resource_type="s3_bucket")
