import re

import pytest

from infrapilot.resources import PostgresRequest, S3BucketRequest
from infrapilot.terraform import INFRA_DIR
from infrapilot.tfvars import render_tfvars

BASE = {"name": "payments-db", "environment": "dev", "team": "payments"}
CASES = [
    ("postgres", PostgresRequest(**BASE, size="small", tags={"cost-center": "cc-1"})),
    ("s3_bucket", S3BucketRequest(**BASE, versioning=True)),
]


def stack_variables(stack: str) -> set[str]:
    text = (INFRA_DIR / "stacks" / stack / "variables.tf").read_text()
    return set(re.findall(r'variable "(\w+)"', text))


@pytest.mark.parametrize(("stack", "resource"), CASES)
def test_every_rendered_key_is_a_stack_variable(stack, resource):
    # Drift guard: a renamed Terraform variable or a new model field fails here, not in plan.
    assert set(render_tfvars(resource)) <= stack_variables(stack)


@pytest.mark.parametrize(("stack", "resource"), CASES)
def test_routing_and_policy_fields_never_reach_terraform(stack, resource):
    out = render_tfvars(resource)
    assert "public" not in out
    assert "resource_type" not in out
    assert out["aws_region"] == "us-east-1"
    assert "region" not in out


def test_render_is_deterministic_and_json_plain():
    resource = CASES[0][1]
    out = render_tfvars(resource)
    assert out == render_tfvars(resource)
    assert list(out) == sorted(out)
    assert out["environment"] == "dev" and type(out["environment"]) is str
