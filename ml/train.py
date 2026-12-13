# [Nis: I-write-it part — written by an agent; review, understand and be ready to rewrite]
"""Fine-tune DistilBERT for intent classification (9 labels).

Usage: uv run python train.py [--epochs 4] [--lr 5e-5] [--bs 16] [--seed 13]

Only data/train.jsonl is read. 10% of it (stratified) is the validation slice used to pick
the best epoch; data/test.jsonl is never touched here (see evaluate.py).
Class imbalance: cross-entropy with inverse-frequency class weights (see ADR 021).
"""

import argparse
import csv
import random
import time
from collections import Counter
from datetime import UTC, datetime

import numpy as np
import torch
from sklearn.metrics import f1_score
from sklearn.model_selection import train_test_split
from torch import nn
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from labels import ARTIFACTS, L2I, LABELS, MAX_LEN, load

BASE = "distilbert-base-uncased"
OUT = ARTIFACTS / "distilbert-intent"
RUNS = ARTIFACTS.parent / "runs.csv"


def device() -> torch.device:
    if torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


def encode(tok, texts):
    return tok(
        texts, padding="max_length", truncation=True, max_length=MAX_LEN, return_tensors="pt"
    )


def class_weights(labels: list[int]) -> torch.Tensor:
    """weight_c = N / (K * n_c): a class with half the average count counts double.
    Normalised so the weights average 1 over samples, which keeps the loss scale (and so
    the learning rate) comparable to the unweighted run."""
    counts = Counter(labels)
    n, k = len(labels), len(LABELS)
    return torch.tensor([n / (k * counts[i]) for i in range(k)], dtype=torch.float)


@torch.no_grad()
def predict(model, enc, dev, bs=64):
    model.eval()
    preds = []
    for i in range(0, enc["input_ids"].shape[0], bs):
        batch = {k: v[i : i + bs].to(dev) for k, v in enc.items()}
        preds += model(**batch).logits.argmax(-1).cpu().tolist()
    return preds


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--lr", type=float, default=5e-5)
    ap.add_argument("--bs", type=int, default=16)
    ap.add_argument("--seed", type=int, default=13)
    ap.add_argument("--no-class-weights", action="store_true")
    args = ap.parse_args()

    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)

    rows = load("train")
    texts = [r["text"] for r in rows]
    y = [L2I[r["label"]] for r in rows]
    tr_x, va_x, tr_y, va_y = train_test_split(
        texts, y, test_size=0.1, stratify=y, random_state=args.seed
    )

    dev = device()
    tok = AutoTokenizer.from_pretrained(BASE)
    model = AutoModelForSequenceClassification.from_pretrained(
        BASE, num_labels=len(LABELS), id2label=dict(enumerate(LABELS)), label2id=L2I
    ).to(dev)

    tr_enc, va_enc = encode(tok, tr_x), encode(tok, va_x)
    tr_y_t = torch.tensor(tr_y)
    weights = None if args.no_class_weights else class_weights(tr_y).to(dev)
    loss_fn = nn.CrossEntropyLoss(weight=weights)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    steps = args.epochs * ((len(tr_x) + args.bs - 1) // args.bs)
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min((s + 1) / (0.1 * steps), max(0.0, (steps - s) / (0.9 * steps)))
    )

    best_f1, best_epoch, t0 = -1.0, 0, time.time()
    for epoch in range(1, args.epochs + 1):
        model.train()
        perm = torch.randperm(len(tr_x))
        total = 0.0
        for i in range(0, len(perm), args.bs):
            idx = perm[i : i + args.bs]
            batch = {k: v[idx].to(dev) for k, v in tr_enc.items()}
            loss = loss_fn(model(**batch).logits, tr_y_t[idx].to(dev))
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
            opt.zero_grad()
            total += loss.item() * len(idx)
        val_pred = predict(model, va_enc, dev)
        f1 = f1_score(va_y, val_pred, average="macro")
        acc = float(np.mean(np.array(val_pred) == np.array(va_y)))
        print(f"epoch {epoch} loss {total / len(tr_x):.4f} val_acc {acc:.3f} val_macro_f1 {f1:.3f}")
        if f1 > best_f1:
            best_f1, best_epoch = f1, epoch
            OUT.mkdir(parents=True, exist_ok=True)
            model.save_pretrained(OUT)
            tok.save_pretrained(OUT)

    new = not RUNS.exists()
    with RUNS.open("a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(
                [
                    "time_utc",
                    "base",
                    "device",
                    "epochs",
                    "lr",
                    "bs",
                    "max_len",
                    "class_weights",
                    "seed",
                    "best_epoch",
                    "val_macro_f1",
                    "train_s",
                ]
            )
        w.writerow(
            [
                datetime.now(UTC).isoformat(timespec="seconds"),
                BASE,
                dev.type,
                args.epochs,
                args.lr,
                args.bs,
                MAX_LEN,
                weights is not None,
                args.seed,
                best_epoch,
                f"{best_f1:.4f}",
                f"{time.time() - t0:.0f}",
            ]
        )
    print(f"best epoch {best_epoch}, val macro F1 {best_f1:.3f}, saved to {OUT}")


if __name__ == "__main__":
    main()
