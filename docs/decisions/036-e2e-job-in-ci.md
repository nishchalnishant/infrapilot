# 036. Playwright approve test runs as its own CI job

## Context
The approve-flow test (ADR 019) only ran locally. The existing `ui` job (typecheck + build) is fast and should keep failing fast without waiting for a browser download.

## Decision
A separate `e2e` job: `npm ci` with the npm cache, a cache of `~/.cache/ms-playwright` keyed on the lockfile, `npx playwright install --with-deps chromium`, then `npm run test:e2e`. The API stays mocked, so the job needs no backend. `test-results/` is uploaded only on failure. The `ui` job keeps typecheck and build.

## Alternatives
- Add the steps to the `ui` job: one fewer runner, but a slow or flaky browser step would hide the typecheck result.
- Run against the real API with fakes: more coverage of contract drift, but needs a test-only server entry point (see ADR 019).

## Consequences
- Roughly one extra minute of CI, in parallel with the other jobs.
- Chromium only; no Firefox or WebKit coverage.
- Contract drift between `ui/lib/api.ts` and the API is still caught by hand only.
- The retry test (failed request, `POST /requests/{id}/retry`) lives in the same spec.

## Addendum: retry button
The UI shows a Retry button next to the error for a request that has an id and is not streaming. It calls `POST /requests/{id}/retry` (ADR 031) and replaces the view with the response. Alternative: auto-retry in the client; rejected because retrying `apply` automatically is unsafe, so a person decides. Covered by a second Playwright test with the retry route mocked.
