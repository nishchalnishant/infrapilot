# 022. Dataset: hand-written seeds plus templated generation

**Status:** accepted (milestone 4)

## Context
The brief wants about 1,000 requests: about 300 by hand, the rest LLM-generated, then deduplicated and spot-checked. There is no LLM key in this environment.

## Decision
- `ml/data/seeds.py`: 320 hand-written-style requests across 9 labels (45 unsupported, 34-36 per type).
- `ml/data/build_dataset.py` expands them with templates (synonyms, environments, teams, sizes, regions), typos, casing and filler styles, to 1,030 rows (320 seed, 667 template, 43 augmented).
- Dedup: exact on normalised text, then near-duplicates by token Jaccard >= 0.9.
- Stratified 80/20 split, seed 13: 824 train, 206 test. Test never feeds hyperparameter choices.
- `ml/data/generate_llm.py` is a stub that would generate extra rows through LiteLLM; it exits cleanly without a key. Generated rows would be tagged `source=llm` and spot-checked.

## Alternatives
- **Wait for an LLM key.** Blocks the milestone.
- **Public datasets.** None match this label set.

## Consequences
- Template rows share structure with seeds, so train/test are closer than real traffic. Treat 98.5% as an upper bound; the 200-case eval suite (M5) with independent cases is the honest check.
- The test set is small (206), so one error is about 0.5 points.
