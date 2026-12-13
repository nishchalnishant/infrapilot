from pathlib import Path

import pytest

from infrapilot.intent import MODEL_LABELS, load_intent_classifier

MODEL_DIR = Path(__file__).parents[2] / "ml" / "artifacts" / "intent-onnx"


def test_missing_dir_returns_none(tmp_path):
    assert load_intent_classifier(str(tmp_path / "nope")) is None
    assert load_intent_classifier(None) is None
    assert load_intent_classifier("") is None


def test_dir_without_model_files_returns_none(tmp_path):
    (tmp_path / "labels.json").write_text("[]")
    assert load_intent_classifier(str(tmp_path)) is None


@pytest.mark.skipif(not (MODEL_DIR / "model.onnx").exists(), reason="intent model not exported")
def test_real_model_predicts_obvious_requests():
    pytest.importorskip("onnxruntime")
    clf = load_intent_classifier(str(MODEL_DIR))
    assert clf is not None
    label, conf = clf.predict("I need a Postgres database in staging for the payments team")
    assert label == "postgres"
    assert 0.5 < conf <= 1.0
    assert clf.predict("tell me a joke")[0] == "unsupported"
    assert set(MODEL_LABELS) >= {label}
