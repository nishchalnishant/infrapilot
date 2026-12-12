"""Readiness checks for the things the API depends on.

Each check returns a CheckResult instead of raising, so /ready can report every
dependency at once rather than stopping at the first failure.
"""

import shutil
import subprocess
from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class CheckResult:
    name: str
    ok: bool
    detail: str


def check_localstack(
    base_url: str, timeout_s: float, client: httpx.Client | None = None
) -> CheckResult:
    """LocalStack exposes /_localstack/health; any 200 means the emulator is up."""
    url = f"{base_url.rstrip('/')}/_localstack/health"
    owns_client = client is None
    client = client or httpx.Client(timeout=timeout_s)
    try:
        response = client.get(url)
    except httpx.HTTPError as exc:
        return CheckResult("localstack", False, f"unreachable: {exc.__class__.__name__}")
    finally:
        if owns_client:
            client.close()
    if response.status_code != 200:
        return CheckResult("localstack", False, f"HTTP {response.status_code}")
    return CheckResult("localstack", True, "ok")


def check_terraform(terraform_bin: str, timeout_s: float) -> CheckResult:
    """The plan node shells out to terraform, so the binary must be on PATH."""
    path = shutil.which(terraform_bin)
    if path is None:
        return CheckResult("terraform", False, f"'{terraform_bin}' not found on PATH")
    try:
        completed = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [path, "version", "-json"],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return CheckResult("terraform", False, "timed out running 'terraform version'")
    if completed.returncode != 0:
        return CheckResult("terraform", False, f"exit code {completed.returncode}")
    return CheckResult("terraform", True, "ok")
