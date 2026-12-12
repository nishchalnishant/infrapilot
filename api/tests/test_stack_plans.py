"""Integration tests: plan each stack and check what Terraform would create.

This is the seed of the milestone 2 terraform_plan node: copy the Terraform code
into an isolated temp dir, write tfvars, init, plan, and read the machine-readable
plan with `terraform show -json` instead of scraping human-readable output.

No LocalStack needed: for brand-new resources the AWS provider makes no API calls
during plan, because the stack skips credential and account-id checks (ADR 004).
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

REPO_ROOT = Path(__file__).resolve().parents[2]
INFRA_DIR = REPO_ROOT / "infra"
TIMEOUT_S = 300


def _tf(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["terraform", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=TIMEOUT_S,
        check=True,
    )


def _plan(tmp_path: Path, stack_name: str, tfvars: dict) -> dict:
    if shutil.which("terraform") is None:
        pytest.skip("terraform binary not installed")
    shutil.copytree(INFRA_DIR, tmp_path / "infra")
    stack = tmp_path / "infra" / "stacks" / stack_name
    (stack / "terraform.tfvars.json").write_text(json.dumps(tfvars))
    _tf(["init", "-input=false", "-no-color"], stack)
    _tf(["plan", "-input=false", "-no-color", "-out=plan.bin"], stack)
    shown = _tf(["show", "-json", "plan.bin"], stack)
    return json.loads(shown.stdout)


def _changes(plan: dict) -> dict[str, dict]:
    """Map resource type -> change, skipping no-ops."""
    return {
        rc["type"]: rc["change"]
        for rc in plan["resource_changes"]
        if rc["change"]["actions"] != ["no-op"]
    }


@pytest.fixture
def planned(tmp_path: Path) -> dict:
    tfvars = {
        "name": "payments-db",
        "environment": "staging",
        "team": "payments",
        "size": "small",
    }
    return _plan(tmp_path, "postgres", tfvars)


def test_plan_creates_exactly_one_private_encrypted_db(planned: dict):
    changes = [rc for rc in planned["resource_changes"] if rc["change"]["actions"] != ["no-op"]]
    assert [(rc["type"], rc["change"]["actions"]) for rc in changes] == [
        ("aws_db_instance", ["create"])
    ]
    after = changes[0]["change"]["after"]
    assert after["identifier"] == "staging-payments-db"
    assert after["instance_class"] == "db.t3.micro"
    assert after["publicly_accessible"] is False
    assert after["storage_encrypted"] is True
    assert after["tags"]["team"] == "payments"
    assert after["tags"]["managed-by"] == "infrapilot"


def test_s3_plan_creates_private_encrypted_versioned_bucket(tmp_path: Path):
    tfvars = {"name": "invoices", "environment": "dev", "team": "billing", "versioning": True}
    changes = _changes(_plan(tmp_path, "s3_bucket", tfvars))
    assert {t: c["actions"] for t, c in changes.items()} == {
        "aws_s3_bucket": ["create"],
        "aws_s3_bucket_public_access_block": ["create"],
        "aws_s3_bucket_server_side_encryption_configuration": ["create"],
        "aws_s3_bucket_versioning": ["create"],
    }
    bucket = changes["aws_s3_bucket"]["after"]
    assert bucket["bucket"] == "dev-invoices"
    assert bucket["force_destroy"] is True
    assert bucket["tags"]["managed-by"] == "infrapilot"
    block = changes["aws_s3_bucket_public_access_block"]["after"]
    assert all(
        block[k]
        for k in (
            "block_public_acls",
            "block_public_policy",
            "ignore_public_acls",
            "restrict_public_buckets",
        )
    )
    versioning = changes["aws_s3_bucket_versioning"]["after"]["versioning_configuration"]
    assert versioning[0]["status"] == "Enabled"
