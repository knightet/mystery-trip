import pytest
from pydantic import BaseModel

from app.agent.llm import FakeLLMClient, LLMError, LLMTransportError, complete_json
from app.config import rules


class Pong(BaseModel):
    n: int


def test_given_timeout_is_used_else_rules_default():
    c = FakeLLMClient(responses=['{"n": 1}', '{"n": 2}'])
    complete_json("s", "u", Pong, client=c, timeout_sec=7.5)
    complete_json("s", "u", Pong, client=c)
    assert c.calls[0]["timeout_sec"] == 7.5
    assert c.calls[1]["timeout_sec"] == float(rules()["generate_timeout_sec"])


def test_valid_answer():
    c = FakeLLMClient(responses=['{"n": 3}'])
    assert complete_json("s", "u", Pong, client=c) == Pong(n=3)
    assert len(c.calls) == 1


def test_code_fence_is_stripped():
    c = FakeLLMClient(responses=['```json\n{"n": 1}\n```'])
    assert complete_json("s", "u", Pong, client=c) == Pong(n=1)


def test_timeout_comes_from_rules_and_schema_is_passed():
    c = FakeLLMClient(responses=['{"n": 1}'])
    complete_json("s", "u", Pong, client=c)
    assert c.calls[0]["timeout_sec"] == rules()["generate_timeout_sec"]
    assert c.calls[0]["json_schema"]["properties"]["n"]


def test_token_cap_from_env(monkeypatch):
    monkeypatch.setenv("LLM_MAX_OUTPUT_TOKENS", "1234")
    c = FakeLLMClient(responses=['{"n": 1}'])
    complete_json("s", "u", Pong, client=c)
    assert c.calls[0]["max_output_tokens"] == 1234


def test_schema_mismatch_returns_error_value_without_retry():
    c = FakeLLMClient(responses=['{"n": "x"}', '{"n": 1}'])
    out = complete_json("s", "u", Pong, client=c)
    assert isinstance(out, LLMError)
    assert out.kind == "schema"
    assert out.attempts == 1
    assert len(c.calls) == 1  # 형식 오류 재요청은 compose_plans만 센다


def test_not_json_returns_error_value():
    c = FakeLLMClient(responses=["답은 이렇습니다", '{"n": 1}'])
    out = complete_json("s", "u", Pong, client=c)
    assert isinstance(out, LLMError) and out.kind == "json"
    assert len(c.calls) == 1


def test_transport_error_retry_recovers():
    c = FakeLLMClient(responses=[LLMTransportError("시간 초과"), '{"n": 2}'])
    assert complete_json("s", "u", Pong, client=c) == Pong(n=2)
    assert len(c.calls) == 2


def test_transport_error_retried_then_error_value():
    c = FakeLLMClient(responses=[LLMTransportError("시간 초과"), LLMTransportError("시간 초과")])
    out = complete_json("s", "u", Pong, client=c)
    assert isinstance(out, LLMError) and out.kind == "transport"
    assert len(c.calls) == 2  # 처음 1번 + 재시도 1번


def test_real_provider_not_connected_is_error_value(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "something")
    out = complete_json("s", "u", Pong)
    assert isinstance(out, LLMError) and out.kind == "config"


@pytest.mark.parametrize("value", ["", "   ", "abc", "12.5", "0", "-5"])
def test_bad_token_cap_is_config_error_and_client_not_called(monkeypatch, value):
    monkeypatch.setenv("LLM_MAX_OUTPUT_TOKENS", value)
    c = FakeLLMClient(responses=['{"n": 1}'])
    out = complete_json("s", "u", Pong, client=c)
    assert isinstance(out, LLMError) and out.kind == "config"
    assert "LLM_MAX_OUTPUT_TOKENS" in out.message
    assert c.calls == []


def test_unset_token_cap_is_config_error(monkeypatch):
    monkeypatch.delenv("LLM_MAX_OUTPUT_TOKENS", raising=False)
    out = complete_json("s", "u", Pong, client=FakeLLMClient(responses=['{"n": 1}']))
    assert isinstance(out, LLMError) and out.kind == "config"
