import llm_baseline


def test_exits_cleanly_without_key(monkeypatch, capsys):
    for k in llm_baseline.KEY_VARS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("sys.argv", ["llm_baseline.py"])
    assert llm_baseline.main() == 0
    assert "pending" in capsys.readouterr().out


def test_prompt_lists_every_label_with_shots():
    from labels import LABELS, load

    prompt = llm_baseline.build_prompt(load("train"))
    for label in LABELS:
        assert f"Label: {label}" in prompt
