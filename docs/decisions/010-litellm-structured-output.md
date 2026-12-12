# 010. LiteLLM with JSON-schema structured output for slot extraction

**Status:** accepted (milestone 2)

## Context
`extract_slots` must turn free text into typed fields without inventing values. We want to switch providers (Gemini, Groq) by config and add fallback in milestone 7. Cost matters: every request makes at least one LLM call.

## Decision
- Call models through LiteLLM's `completion` with `response_format={"type": "json_schema", ...}`, `temperature=0`, a timeout and `num_retries` from settings.
- The schema sent is a **draft** model derived from the strict one: every field nullable with no default value, regexes dropped (`extract.draft_model`). The prompt tells the model to return null for anything not stated. The strict model validates in the next node, so a missing or malformed value becomes a clarifying question rather than an exception.
- Default model `gemini/gemini-flash-lite-latest` (LiteLLM price table: $0.30 / 1M input, $2.50 / 1M output tokens, so roughly $0.0005 per extraction; the free tier covers local use). Groq is the planned fallback.

## Alternatives
- **Native provider SDKs.** Best access to each provider's features, but two code paths and two retry stories. LiteLLM normalises the call and the error types.
- **Tool / function calling instead of response_format.** Works on more models, but adds a "did it call the tool" failure mode. Schema-constrained output is the direct fit for "fill these fields".
- **Free-text JSON with a "respond in JSON" prompt.** No guarantee of shape; more parse failures and retries.
- **Send the strict schema.** The provider would then force the model to emit *some* value for required fields, which is precisely the invention we forbid.

## Consequences
- The draft still uses `extra="forbid"` and enums, so a hallucinated field or out-of-enum value raises in `extract_slots`. Milestone 7 decides whether that retries or becomes a clarify.
- Provider support for JSON schema varies (Gemini drops some keywords). The draft avoids regex patterns partly for this reason.
