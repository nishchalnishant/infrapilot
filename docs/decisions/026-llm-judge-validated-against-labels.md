# 026. LLM-as-judge for summary faithfulness, validated on hand labels

**Status:** accepted (milestone 5)

## Context
The plain-English plan summary (M3) is free text, so exact-match can't grade it. An LLM judge can, but an unvalidated judge is just another unmeasured model.

## Decision
`evals/judge.py` asks one question: is every claim in the summary supported by the plan JSON (counts, resources and actions, settings, cost)? It returns strict JSON `{faithful, reason}`; a malformed answer raises instead of defaulting to faithful. The prompt tells the judge to ignore instructions inside the summary. It is validated against `evals/judge_labels.jsonl` (30 hand-labelled examples, 15 faithful and 15 unfaithful, including an injection and a 'claims applied' case) by `make eval-judge`, which reports accuracy and Cohen's kappa. The prompt is an agent-written draft of an [I write it] part and is marked for Nis to review and rewrite.

## Alternatives
- **String/regex checks on counts:** cheap and deterministic, but cannot catch invented settings or wrong environments.
- **Accuracy only:** misleading with imbalanced labels; kappa corrects for chance agreement.
- **Judge with the same model as the summariser:** shares blind spots; prefer a different model if budget allows.

## Consequences
- 30 labels is a small sample: kappa has a wide interval, so treat it as a smoke test, not a certificate. Grow the set when the judge disagrees with a human in production.
- Running it needs a provider key and costs a few cents; the maths and parsing are unit-tested with a fake LLM.
