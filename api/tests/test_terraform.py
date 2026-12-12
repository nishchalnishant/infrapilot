import stat
import subprocess
from pathlib import Path

import pytest

from infrapilot.terraform import TerraformError, TerraformRunner, summarise_plan


def rc(address, *actions):
    return {"address": address, "type": address.split(".")[0], "change": {"actions": list(actions)}}


def test_summarise_counts_like_terraform_plan_prints():
    plan = {
        "resource_changes": [
            rc("aws_db_instance.a", "create"),
            rc("aws_s3_bucket.b", "update"),
            rc("aws_s3_bucket.c", "delete", "create"),  # replace
            rc("aws_s3_bucket.d", "no-op"),
            rc("data_thing.e", "read"),
        ]
    }
    s = summarise_plan(plan)
    assert (s.add, s.change, s.destroy) == (2, 1, 1)
    assert [r["address"] for r in s.resources] == [
        "aws_db_instance.a",
        "aws_s3_bucket.b",
        "aws_s3_bucket.c",
    ]


def test_summarise_empty_plan():
    s = summarise_plan({})
    assert (s.add, s.change, s.destroy, s.resources) == (0, 0, 0, [])


def fake_terraform(tmp_path: Path, script: str) -> str:
    path = tmp_path / "terraform"
    path.write_text(f"#!/bin/sh\n{script}\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


def test_nonzero_exit_raises_with_stderr(tmp_path):
    tf = fake_terraform(tmp_path, 'echo "boom: bad provider" >&2; exit 1')
    with pytest.raises(TerraformError, match="(?s)init failed:.*boom: bad provider"):
        TerraformRunner(terraform_bin=tf).plan("postgres", {}, tmp_path / "w")


def test_timeout_raises(tmp_path, monkeypatch):
    def slow(*a, **k):
        raise subprocess.TimeoutExpired(cmd="terraform", timeout=0.1)

    monkeypatch.setattr(subprocess, "run", slow)
    with pytest.raises(TerraformError, match="timed out"):
        TerraformRunner(timeout_s=0.1).plan("postgres", {}, tmp_path / "w")


def test_missing_binary_raises(tmp_path):
    with pytest.raises(TerraformError, match="not found"):
        TerraformRunner(terraform_bin=str(tmp_path / "nope")).plan("postgres", {}, tmp_path / "w")


def test_unknown_stack_raises_before_running_terraform(tmp_path):
    with pytest.raises(TerraformError, match="no stack named 'vpc'"):
        TerraformRunner(terraform_bin="/bin/false").plan("vpc", {}, tmp_path / "w")


def test_writes_tfvars_into_an_isolated_copy(tmp_path):
    tf = fake_terraform(tmp_path, 'if [ "$1" = show ]; then echo "{}"; fi')
    work = tmp_path / "w"
    TerraformRunner(terraform_bin=tf).plan("postgres", {"name": "x"}, work)
    assert (work / "infra/stacks/postgres/terraform.tfvars.json").read_text().count('"x"') == 1
