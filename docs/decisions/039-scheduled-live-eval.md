# 039. Scheduled live eval in GitHub Actions

## Context
The offline gate replays recorded extractions, so it cannot see a provider-side change (the ADR 037 tags bug only showed up live). The live eval had been run by hand.

## Decision
A separate workflow, `live-eval.yml`, runs weekly (Mondays 03:30 UTC) and on demand. It fetches the published intent model (ADR 038) and runs the 202-case live eval with `--classifier model --strict` against `evals/thresholds.live.json`. `--strict` makes a breached threshold or a missing key exit 1, so the run goes red and GitHub notifies the owner. The key comes from the `GEMINI_API_KEY` repository secret; `GROQ_API_KEY` is optional. The results go to the job summary and an artifact.

## Alternatives
- **Live eval on every push:** catches problems sooner, but costs money per push, makes CI depend on a provider's uptime, and live numbers vary between runs, which makes it flaky. Rejected.
- **Keep it manual:** free, but drift goes unnoticed until someone remembers to run it.
- **Nightly:** more signal, 7x the calls. Weekly is enough for a portfolio project; change the cron if it isn't.

## Consequences
- About 200 LLM calls a week: $0 on the Gemini free tier, about $0.05 at paid rates.
- A provider outage turns the run red even when the code is fine. The fallback to Groq reduces that when its key is set.
- Scheduled workflows on GitHub stop after 60 days without repository activity; a manual run re-enables them.
- Runs from forks get no secrets, so they fail strict mode. The workflow only runs on schedule and dispatch, not on pull requests.
