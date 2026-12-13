# 035. Trace id is the request id

**Status:** accepted (milestone 6)

## Context
A request pauses (clarify, approval) and resumes in later HTTP calls, possibly after a restart. The history page must link a request to its trace without a lookup table.

## Decision
The request UUID's 128-bit value is the trace id (32 hex chars, exposed as `RequestView.trace_id`). Each API call (create, answer, approve) starts a root span under a synthetic remote parent with that trace id, so all steps of one request land in one trace. Interrupts are recorded as `infrapilot.interrupted`, not as errors.

## Alternatives
- **Random trace ids stored in the checkpoint or metrics DB**: needs a mapping and a write before the first span.
- **One long-lived span across pauses**: spans can't survive restarts or hours of human wait.

## Consequences
- Request id and trace id convert both ways with no storage.
- The trace has several root spans (one per call) rather than one tree; the UI link still lands on the full trace.
- Trace ids are not random: do not treat them as secret.
