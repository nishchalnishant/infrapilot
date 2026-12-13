import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "data"))

from labels import DATA, LABELS, load  # noqa: E402


def test_splits_exist_and_use_known_labels():
    for name in ("train", "test"):
        rows = load(name)
        assert rows
        assert {r["label"] for r in rows} <= set(LABELS)


def test_every_label_in_both_splits():
    assert {r["label"] for r in load("train")} == set(LABELS)
    assert {r["label"] for r in load("test")} == set(LABELS)


def test_no_exact_duplicates_and_no_train_test_overlap():
    def norm(s):
        return "".join(c for c in s.lower() if c.isalnum() or c == " ").strip()

    train = [norm(r["text"]) for r in load("train")]
    test = [norm(r["text"]) for r in load("test")]
    assert len(set(train)) == len(train)
    assert len(set(test)) == len(test)
    assert not set(train) & set(test)


def test_split_is_stratified_about_80_20():
    tr, te = Counter(r["label"] for r in load("train")), Counter(r["label"] for r in load("test"))
    for label in LABELS:
        share = te[label] / (tr[label] + te[label])
        assert 0.15 <= share <= 0.25, (label, share)


def test_build_is_deterministic(tmp_path, monkeypatch):
    import build_dataset

    before = (DATA / "test.jsonl").read_text()
    monkeypatch.setattr(build_dataset, "HERE", DATA)
    build_dataset.main()
    assert (DATA / "test.jsonl").read_text() == before
    assert json.loads(before.splitlines()[0])["label"] in LABELS


def test_class_weights_favour_rare_classes():
    from train import class_weights

    labels = [0] * 80 + [i for i in range(1, len(LABELS)) for _ in range(5)]
    w = class_weights(labels)
    assert w[1] > w[0] and w[1] == w[2]


def test_keyword_baseline_maps_unmodelled_types_to_unsupported():
    from evaluate import keyword_predict

    assert keyword_predict("a postgres db")[0] == "postgres"
    assert keyword_predict("an sqs queue")[0] == "unsupported"


def test_no_eval_request_appears_in_training_data():
    """The eval set (evals/cases.jsonl) must never leak into train/test data."""
    import re

    def norm(s):
        return re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()

    cases = Path(__file__).parents[2] / "evals" / "cases.jsonl"
    evals = {norm(json.loads(line)["request"]) for line in cases.read_text().splitlines() if line}
    assert evals
    data = {norm(r["text"]) for name in ("train", "test") for r in load(name)}
    assert not evals & data, sorted(evals & data)
