# 003. LocalStack with explicit provider endpoints

**Status:** accepted (milestone 1)

## Context
The agent must never touch a real cloud account (CLAUDE.md rule 6). We need an AWS emulator for `apply`, and Terraform has to be pointed at it reliably.

Two facts discovered while building:
1. Since March 2026, the `localstack/localstack` image requires a `LOCALSTACK_AUTH_TOKEN` to start. A free non-commercial "Hobby" account provides one.
2. Several services, including RDS and ElastiCache, are not on the free tier.

## Decision
- Run LocalStack in Docker Compose with the token read from `.env` (never committed).
- Point the AWS provider at LocalStack with an explicit `endpoints {}` block in each stack, not with the `tflocal` wrapper.
- Hard-code dummy credentials (`test`/`test`) in the stack's provider block, so the stack can't pick up real AWS credentials from the environment.
- Use `s3_bucket` or `queue` for the end-to-end `apply` demo, since the free tier covers them. Postgres and Redis stay plan-only.

## Alternatives
- **`tflocal`** (a pip wrapper that generates a provider override at runtime). Less HCL to write, but it's another tool to install in CI and the Docker image, and the override is invisible when reading the code.
- **Moto server or another emulator** (several free forks appeared after the change). No token needed, but they're younger projects with less Terraform coverage. Worth revisiting if the token becomes a problem.
- **Plan-only, no emulator.** Simplest, but then the approve-then-apply flow is never exercised for real.

## Consequences
- Anyone cloning the repo needs a free LocalStack account to run `make up`. Unit tests and plans don't need it (ADR 004).
- The `endpoints` block lists every service our modules use, so a new module may need a new line there.
- `localstack/localstack:latest` is the default image tag; pin a specific version in `.env` once one is tested.
