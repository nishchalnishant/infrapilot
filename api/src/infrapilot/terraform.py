"""Runs `terraform init/plan/show -json` for one stack in an isolated directory.

Each request gets its own copy of infra/ so concurrent requests can't share state
or tfvars, and the saved plan file stays next to the code it was made from (apply
in milestone 3 applies exactly that plan, not a fresh one).
"""

import contextlib
import json
import os
import shutil
import signal
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse

from infrapilot.reliability import retry
from infrapilot.telemetry import span

REPO_ROOT = Path(__file__).resolve().parents[3]
INFRA_DIR = REPO_ROOT / "infra"


class TerraformError(RuntimeError):
    pass


class TerraformTimeoutError(TerraformError):
    pass


class TerraformCommandError(TerraformError):
    """terraform ran and exited non-zero."""


# Apply is allowed only here: RDS and ElastiCache aren't on LocalStack's free tier.
APPLYABLE_STACKS = frozenset({"s3_bucket"})
# Hosts that can only be a local emulator. Anything else (an AWS URL) is refused.
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "localstack", "host.docker.internal"})
DEFAULT_LOCALSTACK_URL = "http://localhost:4566"


def ensure_localstack(url: str) -> None:
    """Raise unless url points at a local emulator. The last line of defence before apply."""
    host = urlparse(url).hostname
    if host not in LOCAL_HOSTS:
        raise TerraformError(f"refusing to apply: endpoint {url!r} is not LocalStack")


@dataclass(frozen=True)
class PlanSummary:
    add: int
    change: int
    destroy: int
    resources: list[dict[str, Any]]  # {"address", "type", "actions"} per non-no-op change


def summarise_plan(plan_json: dict[str, Any]) -> PlanSummary:
    """Count changes the way `terraform plan` prints them. A replace counts as add + destroy."""
    add = change = destroy = 0
    resources = []
    for rc in plan_json.get("resource_changes", []):
        actions = rc["change"]["actions"]
        if actions in (["no-op"], ["read"]):
            continue
        add += "create" in actions
        destroy += "delete" in actions
        change += actions == ["update"]
        resources.append({"address": rc["address"], "type": rc["type"], "actions": actions})
    return PlanSummary(add, change, destroy, resources)


class PlanRunner(Protocol):
    def plan(self, stack: str, tfvars: dict[str, Any], workdir: Path) -> PlanSummary: ...

    def apply(self, stack: str, workdir: Path) -> str: ...


class TerraformRunner:
    def __init__(
        self,
        terraform_bin: str = "terraform",
        timeout_s: float = 300.0,
        plugin_cache_dir: str | None = None,
        infra_dir: Path = INFRA_DIR,
        localstack_url: str = DEFAULT_LOCALSTACK_URL,
        init_retries: int = 2,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.localstack_url = localstack_url
        self.init_retries = init_retries
        self._sleep = sleep
        self.terraform_bin = terraform_bin
        self.timeout_s = timeout_s
        self.plugin_cache_dir = plugin_cache_dir
        self.infra_dir = infra_dir

    def _run(self, args: list[str], cwd: Path, extra_env: dict[str, str] | None = None) -> str:
        with span(f"terraform.{args[0]}") as sp:
            try:
                return self._run_untraced(args, cwd, extra_env)
            except TerraformCommandError:
                sp.set_attribute("terraform.failed", True)
                raise

    def _run_untraced(
        self, args: list[str], cwd: Path, extra_env: dict[str, str] | None = None
    ) -> str:
        env = {**os.environ, "TF_IN_AUTOMATION": "1", **(extra_env or {})}
        if self.plugin_cache_dir:
            Path(self.plugin_cache_dir).mkdir(parents=True, exist_ok=True)
            env["TF_PLUGIN_CACHE_DIR"] = self.plugin_cache_dir
        try:
            # Own process group, so a timeout can kill terraform *and* its provider
            # plugins; `subprocess.run(timeout=)` only kills the direct child.
            proc = subprocess.Popen(  # noqa: S603 - argv list, no shell; binary from settings
                [self.terraform_bin, *args],
                cwd=cwd,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=True,
            )
        except FileNotFoundError as e:
            raise TerraformError(f"terraform binary not found: {self.terraform_bin}") from e
        try:
            stdout, stderr = proc.communicate(timeout=self.timeout_s)
        except subprocess.TimeoutExpired as e:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
            raise TerraformTimeoutError(
                f"terraform {args[0]} timed out after {self.timeout_s}s"
            ) from e
        if proc.returncode != 0:
            raise TerraformCommandError(f"terraform {args[0]} failed:\n{stderr[-2000:]}")
        return stdout

    def plan(self, stack: str, tfvars: dict[str, Any], workdir: Path) -> PlanSummary:
        return summarise_plan(self.plan_json(stack, tfvars, workdir))

    def plan_json(self, stack: str, tfvars: dict[str, Any], workdir: Path) -> dict[str, Any]:
        infra = workdir / "infra"
        shutil.copytree(
            self.infra_dir,
            infra,
            ignore=shutil.ignore_patterns(".terraform", "*.tfstate*", "plan.bin"),
        )
        stack_dir = infra / "stacks" / stack
        if not stack_dir.is_dir():
            raise TerraformError(f"no stack named {stack!r}")
        # The endpoint is baked into plan.bin, so apply uses the one the plan was made with.
        tfvars = {**tfvars, "localstack_endpoint": self.localstack_url}
        (stack_dir / "terraform.tfvars.json").write_text(json.dumps(tfvars, indent=2))
        flags = ["-input=false", "-no-color"]
        # Only `init` is retried: it fetches providers over the network. A failed
        # `plan` is a real answer (bad config), and retrying it just repeats it.
        retry(
            lambda: self._run(["init", *flags], stack_dir),
            is_transient=lambda e: isinstance(e, TerraformCommandError),
            retries=self.init_retries,
            base_s=1.0,
            cap_s=10.0,
            sleep=self._sleep,
        )
        self._run(["plan", *flags, "-out=plan.bin"], stack_dir)
        return json.loads(self._run(["show", "-json", "plan.bin"], stack_dir))

    def apply(self, stack: str, workdir: Path) -> str:
        """Apply the saved plan.bin against LocalStack. Refuses anything else."""
        if stack not in APPLYABLE_STACKS:
            raise TerraformError(f"apply is not allowed for stack {stack!r}")
        stack_dir = workdir / "infra" / "stacks" / stack
        tfvars_file = stack_dir / "terraform.tfvars.json"
        if not (stack_dir / "plan.bin").is_file() or not tfvars_file.is_file():
            raise TerraformError("no saved plan to apply")
        endpoint = json.loads(tfvars_file.read_text()).get(
            "localstack_endpoint", DEFAULT_LOCALSTACK_URL
        )
        ensure_localstack(self.localstack_url)
        ensure_localstack(endpoint)
        # Static fake credentials and no ambient AWS identity, so a real account can't be hit.
        env = {
            "AWS_ACCESS_KEY_ID": "test",
            "AWS_SECRET_ACCESS_KEY": "test",
            "AWS_PROFILE": "",
            "AWS_SESSION_TOKEN": "",
        }
        return self._run(["apply", "-input=false", "-no-color", "plan.bin"], stack_dir, env)
