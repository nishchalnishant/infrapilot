import os
import signal
import stat
import time
from pathlib import Path

import pytest

from infrapilot.terraform import (
    TerraformCommandError,
    TerraformError,
    TerraformRunner,
    TerraformTimeoutError,
    summarise_plan,
)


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
        TerraformRunner(terraform_bin=tf, init_retries=0).plan("postgres", {}, tmp_path / "w")


def test_timeout_raises_and_kills_the_whole_process_group(tmp_path):
    pidfile = tmp_path / "child.pid"
    # A grandchild that would outlive a plain `kill` of the direct child.
    tf = fake_terraform(tmp_path, f"sleep 30 &\necho $! > {pidfile}\nwait")
    with pytest.raises(TerraformTimeoutError, match="timed out"):
        TerraformRunner(terraform_bin=tf, timeout_s=2.0, init_retries=0).plan(
            "postgres", {}, tmp_path / "w"
        )
    pid = int(pidfile.read_text())
    for _ in range(20):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        os.kill(pid, signal.SIGKILL)
        pytest.fail("grandchild survived the timeout")


def test_timeout_is_not_retried(tmp_path):
    counter = tmp_path / "n"
    tf = fake_terraform(tmp_path, f"echo x >> {counter}\nsleep 5")
    with pytest.raises(TerraformTimeoutError):
        TerraformRunner(terraform_bin=tf, timeout_s=1.0, init_retries=3, sleep=lambda s: None).plan(
            "postgres", {}, tmp_path / "w"
        )
    assert counter.read_text().count("x") == 1


def test_init_is_retried_with_backoff_then_succeeds(tmp_path):
    counter = tmp_path / "n"
    tf = fake_terraform(
        tmp_path,
        f"""if [ "$1" = init ]; then
  echo x >> {counter}
  [ $(wc -l < {counter}) -ge 3 ] || {{ echo 'registry unreachable' >&2; exit 1; }}
fi
if [ "$1" = show ]; then echo "{{}}"; fi""",
    )
    sleeps: list[float] = []
    TerraformRunner(terraform_bin=tf, init_retries=2, sleep=sleeps.append).plan(
        "postgres", {}, tmp_path / "w"
    )
    assert counter.read_text().count("x") == 3
    assert len(sleeps) == 2


def test_init_gives_up_after_its_retries(tmp_path):
    counter = tmp_path / "n"
    tf = fake_terraform(tmp_path, f"echo x >> {counter}; echo down >&2; exit 1")
    with pytest.raises(TerraformCommandError, match="init failed"):
        TerraformRunner(terraform_bin=tf, init_retries=2, sleep=lambda s: None).plan(
            "postgres", {}, tmp_path / "w"
        )
    assert counter.read_text().count("x") == 3


def test_plan_failure_is_never_retried(tmp_path):
    counter = tmp_path / "n"
    tf = fake_terraform(
        tmp_path, f'if [ "$1" = plan ]; then echo x >> {counter}; echo "bad config" >&2; exit 1; fi'
    )
    with pytest.raises(TerraformCommandError, match="plan failed"):
        TerraformRunner(terraform_bin=tf, init_retries=3, sleep=lambda s: None).plan(
            "postgres", {}, tmp_path / "w"
        )
    assert counter.read_text().count("x") == 1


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
