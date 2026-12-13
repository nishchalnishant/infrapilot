# 021. DistilBERT fine-tune, class weights, plain PyTorch loop

**Status:** accepted (milestone 4)

## Context
CLAUDE.md suggests ModernBERT-base or DistilBERT. Training runs on a laptop (8 CPUs, Apple GPU via MPS) and inference is on CPU. Classes are imbalanced: `unsupported` is about 17% of rows, `dns_record` and `iam_role` about 8%.

## Decision
- `distilbert-base-uncased` (66M params), `max_len` 64 (requests are short), AdamW lr 5e-5, batch 16, 4 epochs, linear warmup/decay, seed 13.
- Loss weights `N / (K * n_c)` per class. Alternative: oversampling. Weights keep the data as written (no duplicated rows in a tiny set) and cost nothing at runtime.
- 10% stratified validation slice of train picks the best epoch by macro F1. The test split is only read by `evaluate.py`.
- A hand-written loop instead of `Trainer`: about 80 lines, no hidden behaviour, easier to explain in an interview. It is an [I write it] part written by an agent; Nis should rewrite it.
- Runs are appended to `ml/runs.csv`.

## Alternatives
- **ModernBERT-base** (149M): longer context, newer, but about twice the size and slower on CPU; the inputs are one sentence.
- **TF-IDF + logistic regression:** a strong cheap baseline worth adding later; not required by the brief.
- **LoRA:** pointless at 66M params.

## Consequences
- 45 s per run on MPS, so settings can be compared quickly. Only the validation slice may be used for that.
- Accuracy on a templated dataset is optimistic (ADR 022).
