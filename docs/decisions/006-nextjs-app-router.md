# 006. Next.js App Router with Tailwind

**Status:** accepted (milestone 1)

## Context
The UI needs a streaming chat view, a plan viewer, an approval flow, history and an eval dashboard. It has to call the API both from the browser (SSE) and from the server (initial data).

## Decision
Next.js 16 with the App Router, TypeScript in strict mode, and Tailwind CSS v4. The milestone 1 page is a server component that fetches `/ready` with a 3-second timeout and renders the status of each dependency. `output: "standalone"` keeps the Docker image to the server bundle only.

## Alternatives
- **Vite + React SPA.** Simpler build, but no server components, so every page needs a loading state for its first data, and we'd add a router ourselves.
- **Streamlit or Gradio.** Fastest to build in Python, but hard to make the approval flow and SSE streaming feel like a real product, and it shows less frontend skill.

## Consequences
- Two runtimes (Python and Node) to keep healthy in CI and Docker.
- `export const dynamic = "force-dynamic"` is needed on pages that fetch live data, or Next.js will try to pre-render them at build time when the API isn't running.
