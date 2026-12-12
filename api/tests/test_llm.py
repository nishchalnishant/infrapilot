from types import SimpleNamespace

import pytest

from infrapilot import llm as llm_module
from infrapilot.llm import LiteLLMClient


def _response(content: str):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def test_litellm_client_sends_schema_timeout_and_zero_temperature(monkeypatch):
    seen = {}

    def fake_completion(**kwargs):
        seen.update(kwargs)
        return _response('{"size": "small"}')

    monkeypatch.setattr(llm_module.litellm, "completion", fake_completion)
    client = LiteLLMClient("gemini/test", timeout_s=5.0, num_retries=1)
    out = client.complete_json(system="s", user="u", schema={"type": "object"}, schema_name="X")

    assert out == {"size": "small"}
    assert seen["model"] == "gemini/test"
    assert seen["timeout"] == 5.0
    assert seen["num_retries"] == 1
    assert seen["temperature"] == 0
    assert seen["response_format"]["json_schema"] == {"name": "X", "schema": {"type": "object"}}
    assert [m["role"] for m in seen["messages"]] == ["system", "user"]


def test_non_object_json_is_rejected(monkeypatch):
    monkeypatch.setattr(llm_module.litellm, "completion", lambda **_: _response("[1, 2]"))
    with pytest.raises(ValueError, match="JSON object"):
        LiteLLMClient("m", timeout_s=1).complete_json(
            system="", user="", schema={}, schema_name="X"
        )
