"""Intent classification behind a small Protocol (ADR 020).

`OnnxIntentClassifier` runs the fine-tuned DistilBERT exported by `ml/export.py`.
onnxruntime/tokenizers are an optional extra (`uv sync --extra intent`), imported lazily,
so the default install and the unit tests never need them. If the model files are absent
`load_intent_classifier` returns None and the graph keeps the keyword stub.
"""

from pathlib import Path
from typing import Protocol

# Labels the model can predict. Only some have a Terraform module (resources.ResourceType);
# the rest are recognised and reported as "not supported yet" instead of being mislabelled.
MODEL_LABELS = (
    "postgres", "redis", "s3_bucket", "queue", "vm", "vpc", "iam_role", "dns_record",
    "unsupported", "ambiguous",
)  # fmt: skip
MODEL_FILE = "model.onnx"
MAX_LEN = 64  # must match ml/labels.py


class IntentClassifier(Protocol):
    def predict(self, text: str) -> tuple[str, float]:
        """Return (label, confidence in 0..1) for one request."""
        ...


class OnnxIntentClassifier:
    def __init__(self, model_dir: str | Path):
        import json

        import onnxruntime as ort
        from tokenizers import Tokenizer

        d = Path(model_dir)
        self._tok = Tokenizer.from_file(str(d / "tokenizer.json"))
        self._tok.enable_truncation(max_length=MAX_LEN)
        self._labels: list[str] = json.loads((d / "labels.json").read_text())
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1  # single short requests: threads only add overhead
        self._sess = ort.InferenceSession(
            str(d / MODEL_FILE), opts, providers=["CPUExecutionProvider"]
        )

    def predict(self, text: str) -> tuple[str, float]:
        import numpy as np

        enc = self._tok.encode(text)
        ids = np.array([enc.ids], dtype=np.int64)
        mask = np.array([enc.attention_mask], dtype=np.int64)
        logits = self._sess.run(None, {"input_ids": ids, "attention_mask": mask})[0][0]
        e = np.exp(logits - logits.max())
        probs = e / e.sum()
        i = int(probs.argmax())
        return self._labels[i], float(probs[i])


def load_intent_classifier(model_dir: str | None) -> IntentClassifier | None:
    """The ONNX classifier if the model files exist and the extra is installed, else None."""
    if not model_dir:
        return None
    d = Path(model_dir)
    if not all((d / f).is_file() for f in (MODEL_FILE, "tokenizer.json", "labels.json")):
        return None
    try:
        return OnnxIntentClassifier(d)
    except ImportError:
        return None
