# 005. Self-hosted Langfuse from its upstream compose file

**Status:** accepted (milestone 1)

## Context
Milestone 6 sends OpenTelemetry traces to a self-hosted Langfuse. Langfuse v3 is six containers (web, worker, Postgres, ClickHouse, Redis, MinIO) with about 40 environment variables between them.

## Decision
`make langfuse-up` downloads Langfuse's own `docker-compose.yml` at a pinned tag (`LANGFUSE_VERSION` in the Makefile) and runs it as a separate compose project named `langfuse`. Our own `docker-compose.yml` stays at three services. Langfuse takes port 3000, so the InfraPilot UI runs on host port 3001.

## Alternatives
- **Copy the six services into our compose file.** One `docker compose up`, but we'd own 150 lines of config we didn't write and would drift from upstream on every upgrade.
- **Langfuse Cloud free tier.** Zero setup, but traces leave the machine and the brief asks for self-hosted.
- **Jaeger or Grafana Tempo.** Good for generic OTel traces, but no LLM-specific views (token counts, cost, prompt/response).

## Consequences
- Observability is opt-in during development; the core stack starts faster without it.
- Upgrading Langfuse is a one-line change to `LANGFUSE_VERSION`.
- The downloaded file is gitignored; the upstream compose uses placeholder secrets that are fine for local-only use.
