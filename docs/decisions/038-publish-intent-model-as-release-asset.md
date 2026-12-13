# 038. Publish the intent model as a GitHub release asset

## Context
The fine-tuned DistilBERT intent model (ONNX, about 250 MB) was git-ignored under `ml/artifacts/`. A fresh clone and CI therefore ran the keyword stub, the real-model test was skipped, and the headline classifier result in the README could not be reproduced without retraining.

## Decision
- `make train export` produces `ml/artifacts/intent-onnx/` as before. That folder is packed as `intent-onnx.tar.gz` with a `.sha256` file and uploaded to the GitHub release `intent-model-v1`.
- `make fetch-model` (`scripts/fetch_model.sh`) downloads both files with `gh` (or `curl` without it), checks the hash and unpacks into `ml/artifacts/intent-onnx`. It skips the download if the model is already there.
- The CI API job caches the folder under the key `intent-model-v1`, fetches it on a cache miss and installs the `intent` extra. The real-model test now runs, and the offline eval gate runs twice: once with the keyword stub (as before) and once with `--classifier model`.
- A new model means a new tag (`intent-model-v2`): bump the tag in the script and the cache key together.

## Alternatives
- **Commit the model with Git LFS.** Free LFS bandwidth is 1 GB a month, which a few dozen CI runs would use up. Every clone would also pull it.
- **Hugging Face Hub.** This is the conventional home for models and has a model card. It also means another account and token, and a second place to keep in sync. Worth doing if the model is ever shared beyond this repo.
- **Keep it unpublished.** Cheapest, but the README result stays unverifiable and CI never exercises the real model.

## Consequences
- Anyone can reproduce the eval numbers with `make fetch-model`. CI tests the same model the API serves.
- The model is versioned by release tag, not by commit, so the README has to name the tag its numbers came from.
- CI now gates the fine-tuned model too: intent 0.970 and correct outcome 0.980, against the stub's 0.9455 and 0.9455, both under the same thresholds. The run takes about a minute longer, plus a 268 MB download on a cache miss.
- Retraining with the same seed reproduced the published model: val macro F1 0.9353, test accuracy 0.988, macro F1 0.990.
