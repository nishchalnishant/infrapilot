# 007. CI: four parallel jobs on every push

**Status:** accepted (milestone 1)

## Context
Every change should be checked for lint errors, broken tests, invalid Terraform and a broken UI build before it lands. Milestone 5 adds the eval suite as a quality gate in the same pipeline.

## Decision
GitHub Actions workflow `.github/workflows/ci.yml` with four parallel jobs:
1. **api**: `uv sync --frozen`, ruff lint and format check, `pytest -m "not integration"`.
2. **terraform**: `terraform fmt -check`, `init -backend=false` + `validate` for every module and stack, then the postgres plan integration test (no LocalStack needed, ADR 004).
3. **ui**: `npm ci`, `tsc --noEmit`, `next build`.
4. **compose**: `docker compose config --quiet` to catch YAML and interpolation errors.

Tests that need the Terraform binary are marked `@pytest.mark.integration`, so `make test` stays fast and works without Terraform installed.

## Alternatives
- **One sequential job.** Simpler file, but slower, and a lint failure in the UI would hide a failing Python test.
- **Run LocalStack in CI with a CI auth token.** Needed later for an apply test; not needed for plans, so it's left out until then.

## Consequences
- The Terraform version is pinned once in the workflow `env` and must match `api/Dockerfile`.
- Concurrency cancels superseded runs on the same branch.
