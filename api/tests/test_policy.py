import dataclasses

import pytest

from infrapilot.policy import (
    NO_PUBLIC,
    PROD_COST_CENTER,
    STAGING_MAX_SIZE,
    Violation,
    check,
)
from infrapilot.resources import PostgresRequest, S3BucketRequest

BASE = {"name": "payments-db", "team": "payments"}


def pg(**overrides) -> PostgresRequest:
    return PostgresRequest(**{**BASE, "environment": "dev", "size": "small", **overrides})


def s3(**overrides) -> S3BucketRequest:
    return S3BucketRequest(**{**BASE, "environment": "dev", **overrides})


def rules(resource) -> list[str]:
    return [v.rule for v in check(resource)]


# --- happy paths ------------------------------------------------------------


@pytest.mark.parametrize(
    "resource",
    [
        pg(),
        pg(environment="staging", size="medium"),
        pg(environment="prod", size="large", tags={"cost-center": "cc-123"}),
        s3(),
        s3(environment="staging"),
        s3(environment="prod", tags={"cost-center": "cc-9"}),
    ],
)
def test_allowed_requests_have_no_violations(resource):
    assert check(resource) == []


# --- no-public --------------------------------------------------------------


@pytest.mark.parametrize("resource", [pg(public=True), s3(public=True)])
def test_public_is_rejected_for_every_type(resource):
    (v,) = check(resource)
    assert v.rule == NO_PUBLIC
    assert v.field == "public"


# --- staging-max-size -------------------------------------------------------


def test_large_in_staging_is_rejected():
    (v,) = check(pg(environment="staging", size="large"))
    assert v.rule == STAGING_MAX_SIZE
    assert v.field == "size"


@pytest.mark.parametrize("env", ["dev", "prod"])
def test_large_outside_staging_is_not_this_rules_business(env):
    tags = {"cost-center": "cc-1"} if env == "prod" else {}
    assert STAGING_MAX_SIZE not in rules(pg(environment=env, size="large", tags=tags))


def test_types_without_size_never_trip_the_size_rule():
    assert STAGING_MAX_SIZE not in rules(s3(environment="staging"))


# --- prod-cost-center -------------------------------------------------------


@pytest.mark.parametrize(
    "tags",
    [{}, {"owner": "x"}, {"cost-center": ""}, {"cost-center": "   "}],
    ids=["no-tags", "other-tag", "empty", "blank"],
)
def test_prod_needs_a_non_blank_cost_center(tags):
    (v,) = check(s3(environment="prod", tags=tags))
    assert v.rule == PROD_COST_CENTER
    assert v.field == "tags"


def test_cost_center_is_not_required_outside_prod():
    assert check(pg(environment="staging")) == []


# --- behaviour across rules -------------------------------------------------


def test_all_violations_are_reported_in_rule_order():
    resource = pg(environment="prod", public=True)  # public + missing cost-center
    assert rules(resource) == [NO_PUBLIC, PROD_COST_CENTER]


def test_messages_are_human_readable():
    violations = check(pg(environment="staging", size="large", public=True))
    assert len(violations) == 2
    for v in violations:
        assert isinstance(v, Violation)
        assert v.message and v.message[0].isupper() and v.message.endswith(".")


def test_violations_are_immutable_and_check_is_pure():
    resource = pg(public=True)
    first = check(resource)
    assert check(resource) == first
    with pytest.raises(dataclasses.FrozenInstanceError):
        first[0].rule = "nope"
