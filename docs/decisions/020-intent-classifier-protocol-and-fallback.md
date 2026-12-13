# 020. Intent classifier behind a Protocol, optional ONNX extra, keyword fallback

**Status:** accepted (milestone 4)

## Context
The classify node must use a fine-tuned model, but the API's default install and CI unit tests must stay light (no torch, no 270 MB weights). The brief lists 8 resource types, yet only postgres and s3_bucket have Terraform modules.

## Decision
- `infrapilot.intent.IntentClassifier` is a Protocol: `predict(text) -> (label, confidence)`. `OnnxIntentClassifier` implements it with `onnxruntime` + `tokenizers` only (extra `intent` in `api/pyproject.toml`).
- `load_intent_classifier(dir)` returns None when the directory, model files or the extra are missing. `build_graph(..., intent=None)` then uses the keyword classifier, so a fresh clone still works.
- The model predicts all 9 labels. A label without a module (redis, queue, vm, vpc, iam_role, dns_record) becomes a rejection with a specific reason ("recognised, can't create that yet"), not a clarify loop. When a module is added, it is only a registry change.
- Below `classify_threshold` on a supported label the node keeps the type and the router asks a clarifying question.
- Tests use a fake classifier; one test runs the real model and is skipped when the files are absent.

## Alternatives
- **Train only on the 2 modelled types.** Hides the product's real input distribution; "make me a queue" would be forced into postgres or unsupported with no signal.
- **Make torch/transformers a hard API dependency.** Slow installs and CI, large images.
- **Serve the model as a separate service** (CLAUDE.md section 2 sketch). More moving parts; in-process ONNX at ~50 ms is enough for now.

## Consequences
- Weights live in `ml/artifacts/` (git-ignored); `make train export` reproduces them.
- The keyword stub stays as the fallback and as an eval baseline.
