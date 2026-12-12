"""Integration test: plan the postgres stack and check what Terraform would create.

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


@pytest.fixture
def planned(tmp_path: Path) -> dict:
    if shutil.which("terraform") is None:
        pytest.skip("terraform binary not installed")
    shutil.copytree(INFRA_DIR, tmp_path / "infra")
    stack = tmp_path / "infra" / "stacks" / "postgres"
    tfvars = {
        "name": "payments-db",
        "environment": "staging",
        "team": "payments",
        "size": "small",
    }
    (stack / "terraform.tfvars.json").write_text(json.dumps(tfvars))
    _tf(["init", "-input=false", "-no-color"], stack)
    _tf(["plan", "-input=false", "-no-color", "-out=plan.bin"], stack)
    shown = _tf(["show", "-json", "plan.bin"], stack)
    return json.loads(shown.stdout)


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
