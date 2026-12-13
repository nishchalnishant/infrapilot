"""Evaluate classifiers on data/test.jsonl: accuracy, macro F1, per-class P/R/F1,
confusion matrix, and single-request CPU latency (p50/p95).

Usage: uv run python evaluate.py
Runs the exported ONNX model through the same `OnnxIntentClassifier` the API uses, and
the keyword stub from the API. Writes reports/{results.json, <name>_per_class.md,
<name>_confusion.csv, <name>_confusion.png}. The LLM baseline is llm_baseline.py.
"""

import csv
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score

from labels import ARTIFACTS, LABELS, REPORTS, load

sys.path.insert(0, str(Path(__file__).parents[1] / "api" / "src"))


def keyword_predict(text: str) -> tuple[str, float]:
    from infrapilot.graph.classify import score

    rt, conf = score(text)
    if rt and conf < 0.7:  # several types matched: the graph would clarify
        return "ambiguous", conf
    return (rt.value if rt else "unsupported"), conf


def percentile(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def run(name: str, predict, test: list[dict]) -> dict:
    for r in test[:10]:  # warm-up
        predict(r["text"])
    preds, lat = [], []
    for r in test:
        t = time.perf_counter()
        preds.append(predict(r["text"])[0])
        lat.append((time.perf_counter() - t) * 1000)
    y = [r["label"] for r in test]
    rep = classification_report(y, preds, labels=LABELS, zero_division=0, output_dict=True)
    cm = confusion_matrix(y, preds, labels=LABELS)
    REPORTS.mkdir(exist_ok=True)

    lines = ["| class | precision | recall | F1 | support |", "|---|---|---|---|---|"]
    for c in LABELS:
        m = rep[c]
        lines.append(
            f"| {c} | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1-score']:.3f} "
            f"| {int(m['support'])} |"
        )
    (REPORTS / f"{name}_per_class.md").write_text("\n".join(lines) + "\n")
    with (REPORTS / f"{name}_confusion.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["true\\pred", *LABELS])
        for c, row in zip(LABELS, cm.tolist(), strict=True):
            w.writerow([c, *row])
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig, ax = plt.subplots(figsize=(7, 6))
        ax.imshow(cm, cmap="Blues")
        ax.set_xticks(range(len(LABELS)), LABELS, rotation=45, ha="right")
        ax.set_yticks(range(len(LABELS)), LABELS)
        for i in range(len(LABELS)):
            for j in range(len(LABELS)):
                if cm[i, j]:
                    ax.text(
                        j,
                        i,
                        cm[i, j],
                        ha="center",
                        va="center",
                        color="white" if cm[i, j] > cm.max() / 2 else "black",
                    )
        ax.set_xlabel("predicted")
        ax.set_ylabel("true")
        ax.set_title(f"{name}: test confusion matrix")
        fig.tight_layout()
        fig.savefig(REPORTS / f"{name}_confusion.png", dpi=110)
        plt.close(fig)
    except ImportError:
        pass
    wrong = [
        (r["text"], r["label"], p) for r, p in zip(test, preds, strict=True) if r["label"] != p
    ]
    return {
        "n": len(test),
        "accuracy": accuracy_score(y, preds),
        "macro_f1": f1_score(y, preds, labels=LABELS, average="macro", zero_division=0),
        "p50_ms": statistics.median(lat),
        "p95_ms": percentile(lat, 0.95),
        "errors": wrong[:15],
    }


def main() -> None:
    test = load("test")
    results = {}
    results["keyword"] = run("keyword", keyword_predict, test)
    from infrapilot.intent import OnnxIntentClassifier

    clf = OnnxIntentClassifier(ARTIFACTS / "intent-onnx")
    results["finetuned_onnx"] = run("finetuned_onnx", clf.predict, test)
    (REPORTS / "results.json").write_text(json.dumps(results, indent=2))
    for k, v in results.items():
        print(
            f"{k}: acc {v['accuracy']:.3f} macroF1 {v['macro_f1']:.3f} "
            f"p50 {v['p50_ms']:.2f}ms p95 {v['p95_ms']:.2f}ms"
        )
    print("fine-tuned errors:", *results["finetuned_onnx"]["errors"], sep="\n  ")
    np.set_printoptions(linewidth=200)


if __name__ == "__main__":
    main()
