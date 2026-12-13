# 019. Playwright test mocks the API

## Context
The approve flow must be covered end to end in the browser, but CI and local runs have no LLM keys and no Terraform/LocalStack guarantee.

## Decision
One test (`ui/e2e/approve.spec.ts`) serves a production build of the UI and stubs `/requests/stream` and `/requests/{id}/approve/stream` with `page.route`, returning canned SSE bodies. It checks steps, plan counts, cost, rendered markdown summary, the approve request body and the final outcome.

## Alternatives
- Real backend with fakes: needs a test-only server entry point; heavier and slower.
- Component tests only: would not exercise the real fetch/stream parsing path.

## Consequences
- Fast and hermetic, but it will not catch UI/API contract drift; the API's own stream tests (`test_stream_api.py`) cover the server side and `ui/lib/api.ts` types mirror them by hand.
