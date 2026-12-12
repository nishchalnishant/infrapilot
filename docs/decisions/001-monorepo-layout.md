# 001. One repo, split by deployable

**Status:** accepted (milestone 1)

## Context
InfraPilot has four parts that change together: the Python API and agent, the Next.js UI, the Terraform modules the agent plans against, and (later) the eval suite and classifier training code. A change to a module's variables usually means a change to the Pydantic model and the tfvars renderer in the same commit.

## Decision
One repository with a top-level folder per deployable or artifact:

```
api/      FastAPI app, LangGraph workflow, tests (Python, uv)
ui/       Next.js App Router app (TypeScript, Tailwind)
infra/    modules/<resource>/ reusable modules, stacks/<resource>/ root configs the agent plans
docs/     ADRs and milestone notes
evals/    (milestone 5) cases.jsonl, thresholds.json
ml/       (milestone 4) classifier dataset, training, ONNX export
```

## Alternatives
- **Separate repos for API, UI and modules.** Cleaner ownership in a big org, but a variable change becomes three PRs and CI can't test the contract between them in one run.
- **Python package at the repo root.** Fewer folders, but the UI's `node_modules` and Python tooling would collide at the root, and Docker build contexts get bigger.

## Consequences
- One CI workflow can test the API, UI and Terraform together on every push.
- Each Docker image builds from its own folder, so build contexts stay small.
- The Makefile is the single entry point (`make help`).
