from types import SimpleNamespace

import litellm
import pytest

from infrapilot import llm as llm_module
from infrapilot.llm import LiteLLMClient
from infrapilot.reliability import LLMTimeoutError, LLMUnavailableError, backoff_delay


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
    assert seen["num_retries"] == 0  # we retry ourselves, LiteLLM must not
    assert seen["temperature"] == 0
    assert seen["response_format"]["json_schema"] == {"name": "X", "schema": {"type": "object"}}
    assert [m["role"] for m in seen["messages"]] == ["system", "user"]


def test_non_object_json_is_rejected(monkeypatch):
    monkeypatch.setattr(llm_module.litellm, "completion", lambda **_: _response("[1, 2]"))
    # A non-object reply counts as a failed model; with no fallback, that's exhaustion.
    with pytest.raises(LLMUnavailableError) as ei:
        LiteLLMClient("m", timeout_s=1).complete_json(
            system="", user="", schema={}, schema_name="X"
        )
    assert "ValueError" in str(ei.value)


# --- fallback, retries, backoff (ADR 028, 029) ---


def timeout():
    return litellm.Timeout("slow", model="m", llm_provider="p")


def http_error(cls, code):
    return cls(message=f"http {code}", model="m", llm_provider="p")


def scripted(monkeypatch, script):
    """script: model -> list of outcomes (exception to raise, or JSON string)."""
    calls: list[str] = []

    def fake(**kw):
        calls.append(kw["model"])
        outcome = script[kw["model"]].pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return _response(outcome)

    monkeypatch.setattr(llm_module.litellm, "completion", fake)
    return calls


def client(models, retries=2, sleeps=None, rand=lambda: 0.5):
    sleeps = sleeps if sleeps is not None else []
    return LiteLLMClient(
        models, timeout_s=1, num_retries=retries, sleep=sleeps.append, rand=rand
    ), sleeps


def call(c):
    return c.complete_json(system="", user="", schema={}, schema_name="X")


def test_backoff_is_exponential_capped_and_fully_jittered():
    assert backoff_delay(0, 0.5, 8, lambda: 1.0) == 0.5
    assert backoff_delay(2, 0.5, 8, lambda: 1.0) == 2.0
    assert backoff_delay(10, 0.5, 8, lambda: 1.0) == 8.0  # capped
    assert backoff_delay(3, 0.5, 8, lambda: 0.0) == 0.0  # full jitter can be zero
    assert backoff_delay(3, 0.5, 8, lambda: 0.25) == 1.0


def test_transient_error_is_retried_on_the_same_model(monkeypatch):
    calls = scripted(monkeypatch, {"a": [timeout(), '{"x": 1}'], "b": []})
    c, sleeps = client(["a", "b"])
    assert call(c) == {"x": 1}
    assert calls == ["a", "a"]
    assert sleeps == [0.25]  # rand 0.5 * base 0.5 * 2**0
    assert c.last_model == "a" and c.fallbacks == []


def test_rate_limit_and_5xx_are_transient(monkeypatch):
    errs = [http_error(litellm.RateLimitError, 429), http_error(litellm.InternalServerError, 500)]
    calls = scripted(monkeypatch, {"a": [*errs, '{"x": 1}']})
    c, sleeps = client(["a"])
    assert call(c) == {"x": 1}
    assert calls == ["a"] * 3 and len(sleeps) == 2


def test_exhausted_retries_fall_back_to_the_next_model(monkeypatch):
    calls = scripted(monkeypatch, {"a": [timeout()] * 3, "b": ['{"x": 2}']})
    c, sleeps = client(["a", "b"])
    assert call(c) == {"x": 2}
    assert calls == ["a", "a", "a", "b"]
    assert len(sleeps) == 2  # no sleep after the last attempt on a model
    assert c.last_model == "b"
    assert c.fallbacks == [("a", "Timeout")]


def test_4xx_is_not_retried_but_does_fall_back(monkeypatch):
    calls = scripted(
        monkeypatch,
        {"a": [http_error(litellm.BadRequestError, 400)], "b": ['{"x": 3}']},
    )
    c, sleeps = client(["a", "b"])
    assert call(c) == {"x": 3}
    assert calls == ["a", "b"] and sleeps == []
    assert c.fallbacks == [("a", "BadRequestError")]


def test_invalid_json_falls_back_without_retry(monkeypatch):
    calls = scripted(monkeypatch, {"a": ["not json"], "b": ['{"x": 4}']})
    c, sleeps = client(["a", "b"])
    assert call(c) == {"x": 4}
    assert calls == ["a", "b"] and sleeps == []


def test_all_models_failing_raises_unavailable(monkeypatch):
    scripted(
        monkeypatch,
        {
            "a": [http_error(litellm.InternalServerError, 503)] * 3,
            "b": [http_error(litellm.BadRequestError, 400)],
        },
    )
    c, _ = client(["a", "b"])
    with pytest.raises(LLMUnavailableError) as ei:
        call(c)
    assert not isinstance(ei.value, LLMTimeoutError)
    assert [m for m, _ in ei.value.attempts] == ["a", "b"]
    assert c.last_model is None


def test_all_timing_out_raises_the_timeout_subclass(monkeypatch):
    scripted(monkeypatch, {"a": [timeout()] * 3, "b": [timeout()] * 3})
    c, _ = client(["a", "b"])
    with pytest.raises(LLMTimeoutError):
        call(c)
