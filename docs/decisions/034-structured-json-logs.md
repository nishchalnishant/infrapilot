# 034. Structured JSON logs with trace and span ids

**Status:** accepted (milestone 6)

## Context
CLAUDE.md requires structured JSON logs with the trace id on every line. Logs may end up in shared places, and requests contain user text.

## Decision
A stdlib `logging.Formatter` (`logging_setup.py`) emits one JSON object per line: `ts`, `level`, `logger`, `message`, `trace_id`, `span_id` (read from the current OTel span, null outside one) plus fields passed via `extra=`. Exceptions log only the type name, not message or traceback text. Prompts and secrets are not logged. Configuration is idempotent.

## Alternatives
- **structlog / python-json-logger**: richer, but a new dependency for ~40 lines of code.
- **OTel logs SDK**: still experimental in Python; adds an export path we can't test offline.

## Consequences
- Any log line joins to a trace by `trace_id`.
- Dropping exception messages costs debuggability; the trace carries the failure reason and the type.

