"""Export the fine-tuned model to ONNX (torch.onnx) for the API to load.

Usage: uv run python export.py
Writes artifacts/intent-onnx/{model.onnx, tokenizer.json, labels.json} and checks the ONNX
logits against PyTorch on a few requests.
"""

import json
import shutil

import numpy as np
import onnxruntime as ort
import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from labels import ARTIFACTS, LABELS, MAX_LEN

SRC = ARTIFACTS / "distilbert-intent"
OUT = ARTIFACTS / "intent-onnx"
CHECK = ["I need a Postgres database in staging", "make an sqs queue", "tell me a joke"]


class Wrap(torch.nn.Module):
    def __init__(self, m):
        super().__init__()
        self.m = m

    def forward(self, input_ids, attention_mask):
        return self.m(input_ids=input_ids, attention_mask=attention_mask).logits


def main() -> None:
    tok = AutoTokenizer.from_pretrained(SRC)
    model = (
        AutoModelForSequenceClassification.from_pretrained(SRC, attn_implementation="eager")
        .eval()
        .cpu()
    )
    OUT.mkdir(parents=True, exist_ok=True)
    refs = []
    for text in CHECK:  # reference logits before tracing, which can touch module state
        e = tok(text, return_tensors="pt", truncation=True, max_length=MAX_LEN)
        with torch.no_grad():
            refs.append(model(**e).logits.numpy())
    enc = tok(CHECK[0], return_tensors="pt", truncation=True, max_length=MAX_LEN)
    path = OUT / "model.onnx"
    torch.onnx.export(
        Wrap(model),
        (enc["input_ids"], enc["attention_mask"]),
        str(path),
        input_names=["input_ids", "attention_mask"],
        output_names=["logits"],
        dynamic_axes={
            "input_ids": {0: "batch", 1: "seq"},
            "attention_mask": {0: "batch", 1: "seq"},
            "logits": {0: "batch"},
        },
        opset_version=17,
        dynamo=False,
    )
    shutil.copy(SRC / "tokenizer.json", OUT / "tokenizer.json")
    (OUT / "labels.json").write_text(json.dumps(LABELS))

    sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    for text, ref in zip(CHECK, refs, strict=True):
        e = tok(text, return_tensors="pt", truncation=True, max_length=MAX_LEN)
        got = sess.run(
            None,
            {"input_ids": e["input_ids"].numpy(), "attention_mask": e["attention_mask"].numpy()},
        )[0]
        diff = float(np.abs(ref - got).max())
        ok = diff < 1e-2 and ref.argmax() == got.argmax()
        assert ok, f"onnx != torch for {text!r}: max diff {diff}"
    print(f"exported to {OUT} ({path.stat().st_size / 1e6:.0f} MB), matches torch")


if __name__ == "__main__":
    main()
