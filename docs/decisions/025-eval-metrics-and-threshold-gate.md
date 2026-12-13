# 025. Eval metrics and the threshold gate

**Status:** accepted (milestone 5)

## Context
CLAUDE.md section 6 lists the metrics and requires CI to fail when one drops. We need definitions precise enough to argue about.

## Decision
Metrics: intent accuracy (resource type, with `unsupported` and `ambiguous` as classes), field exact match (slots equal `expected_fields`, over cases that expect fields), correct-outcome rate (plan/clarify/reject), policy-violation catch rate (cases tagged `policy_violation` that never reached a plan; must be 1.0), clarification rate, p50/p95 latency, cost per request (0 offline). `evals/thresholds.json` holds `{metric: {min, max}}`; thresholds are the offline baseline minus a small margin, except policy catch rate (1.0) and cost (max 0). A missing metric counts as a violation. Results go to `evals/results/latest.{json,md}` (git-ignored) with the failing cases listed.

## Alternatives
- **Single aggregate score:** hides a policy regression behind good intent accuracy.
- **Fail on any failing case:** the keyword stub fails 11 cases on purpose (ADR 027); the gate would be permanently red.
- **Tight thresholds (exact baseline):** every harmless case addition would need a threshold edit.

## Consequences
- Ratchet by hand: when M4 lifts accuracy, raise the thresholds in the same commit.
- Latency thresholds on shared CI runners are generous to avoid flakes, so they only catch order-of-magnitude regressions.
