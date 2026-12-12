# 002. Python 3.12, uv, FastAPI and Pydantic v2

**Status:** accepted (milestone 1)

## Context
The backend has to serve a JSON API, stream events to the UI (SSE, milestone 3), validate structured LLM output against strict schemas, and run the LangGraph workflow. Builds must be reproducible in Docker and CI.

## Decision
- **uv** for dependency management, with a committed `uv.lock` and `.python-version` pinned to 3.12. CI and the Dockerfile both run `uv sync --frozen`, so they install exactly what's locked.
- **FastAPI** for the HTTP layer: async, native SSE support via `StreamingResponse`, and request/response models are Pydantic.
- **Pydantic v2** for every schema: resource-type payloads (milestone 2), settings (`pydantic-settings`), and the JSON schema we hand the LLM for structured output. One model is both the validator and the LLM's contract.

## Alternatives
- **Poetry or pip-tools** instead of uv. Both work; uv is much faster and does Python version management too, which removes pyenv from the setup.
- **Flask or Django.** No first-class async or typed request models. Django brings an ORM and admin we don't need.
- **Dataclasses + jsonschema** instead of Pydantic. More code to write the same validation, and no automatic JSON schema export.

## Consequences
- `/health` (liveness) never touches dependencies; `/ready` (readiness) reports each dependency separately and returns 503 if any fails. This split matters once an orchestrator restarts containers: a slow LocalStack shouldn't kill a healthy API.
- Readiness checks are injected into `create_app()`, so tests don't need LocalStack or Terraform.
