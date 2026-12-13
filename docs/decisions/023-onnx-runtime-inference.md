# 023. ONNX export and onnxruntime + tokenizers at inference

**Status:** accepted (milestone 4)

## Context
The API needs CPU inference without torch or transformers.

## Decision
- `torch.onnx.export` (TorchScript path, `dynamo=False`, opset 17, dynamic batch and sequence axes), eager attention. `export.py` compares ONNX and torch logits (max diff < 1e-2, same argmax) before finishing.
- Compute the torch reference logits before calling the exporter: tracing left the module in a state that changed its outputs (a 0.4 logit shift) when reference logits were computed afterwards.
- Inference: `tokenizers` loads `tokenizer.json`; `onnxruntime` CPU provider with 1 intra-op thread; softmax over logits gives the confidence.
- Latency is measured per single request (p50/p95 over the test set, one thread).

## Alternatives
- **optimum:** more dependencies for the same result.
- **int8 dynamic quantisation:** likely 2-3x faster, small accuracy cost; not done yet, worth measuring.
- **More threads:** faster per call but hurts under concurrent requests.

## Consequences
- p50 about 53 ms single-threaded on this machine. Fine next to LLM calls (seconds) but slow for DistilBERT; quantisation is the next step.
- The model file is 268 MB (fp32), so it stays out of git.
