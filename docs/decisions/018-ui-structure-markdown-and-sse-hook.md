# 018. UI structure, markdown sanitising and the SSE hook

## Context
Milestone 3 needs a chat page that streams graph steps, a plan viewer with approval, and a history page. Model text is untrusted and the stream is a POST, so the browser `EventSource` cannot be used.

## Decision
- App Router pages: `/` (chat), `/history`, `/status` (old M1 page). Client components call the API directly at `NEXT_PUBLIC_API_URL` (default http://localhost:8000); no Next proxy, to keep one moving part.
- Model text (question, summary) renders through `react-markdown` with `skipHtml` and no `rehype-raw`; links only for http(s). Never `dangerouslySetInnerHTML`.
- `useEventStream` uses `fetch` + `TextDecoderStream` to parse `event:`/`data:` frames, with an `AbortController` aborted on cancel and unmount. Cancel also POSTs `/requests/{id}/cancel` so the server records it durably (ADR 017).
- Plain Tailwind, no component library.

## Alternatives
- `EventSource`: GET only, no body, no abort-with-POST. A GET-with-id design would put the request text in a URL.
- A Next route handler as proxy: hides the API URL but adds a hop that must also stream.
- `rehype-sanitize` over raw HTML: more permissive than needed; skipping HTML entirely is simpler.

## Consequences
- The API needs CORS for the UI origin. The hook is hand-written, so frame parsing is ours to test (`parseFrame`).
