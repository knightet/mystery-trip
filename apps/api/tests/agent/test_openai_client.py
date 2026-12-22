"""OpenAIClient 테스트. 네트워크 없이 가짜 SDK로 돈다. live 1개만 실제 호출 (`-m live`로만 실행)."""

import os
import time
from types import SimpleNamespace as NS

import httpx
import openai
import pytest
from dotenv import dotenv_values
from pydantic import BaseModel, Field

from app.agent.llm import FakeLLMClient, LLMError, LLMTransportError, complete_json, get_client
from app.agent.openai_client import OpenAIClient, to_strict_schema
from app.config import rules
from app.paths import REPO_ROOT

SECRET = "sk-test-SECRET-1234"


class Inner(BaseModel):
    name: str = Field(min_length=1)
    tags: list[str] = Field(default_factory=list, max_length=3)


class Outer(BaseModel):
    heading: str = "x"
    inner: Inner
    maybe: int | None = None


def ok_response(text='{"n": 1}', **over):
    base = dict(
        status="completed",
        output=[NS(type="message", content=[NS(type="output_text", text=text)])],
        output_text=text,
        incomplete_details=None,
        usage=NS(
            input_tokens=5, output_tokens=7, total_tokens=12, output_tokens_details=NS(reasoning_tokens=2)
        ),
    )
    base.update(over)
    return NS(**base)


class FakeSDK:
    def __init__(self, result=None, delay=0.0):
        self.result, self.delay = result, delay
        self.calls, self.closed = [], 0
        self.responses = NS(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        if self.delay:
            time.sleep(self.delay)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

    def close(self):
        self.closed += 1


def client_with(sdk, **kw):
    return OpenAIClient("some-model", SECRET, sdk_factory=lambda t: sdk, **kw)


def call(c, timeout=5.0, tokens=100, schema=None):
    return c.complete(
        "sys", "usr", json_schema=schema or {"type": "object"}, timeout_sec=timeout, max_output_tokens=tokens
    )


def test_request_shape():
    sdk = FakeSDK(ok_response())
    c = client_with(sdk)
    assert call(c, timeout=7, tokens=321, schema=Outer.model_json_schema()) == '{"n": 1}'
    kw = sdk.calls[0]
    assert kw["model"] == "some-model"
    assert kw["instructions"] == "sys" and kw["input"] == "usr"
    assert kw["reasoning"] == {"effort": "low"}
    assert kw["max_output_tokens"] == 321 and kw["timeout"] == 7
    fmt = kw["text"]["format"]
    assert fmt["type"] == "json_schema" and fmt["strict"] is True
    assert fmt["schema"]["additionalProperties"] is False
    assert c.last_usage == {"input_tokens": 5, "output_tokens": 7, "total_tokens": 12, "reasoning_tokens": 2}
    assert sdk.closed == 1


def test_strict_schema_rules():
    s = to_strict_schema(Outer.model_json_schema())
    assert s["required"] == ["heading", "inner", "maybe"]
    inner = s["$defs"]["Inner"]
    assert inner["additionalProperties"] is False and inner["required"] == ["name", "tags"]
    text = str(s)
    for bad in ("default", "minLength", "maxItems", "'title'"):
        assert bad not in text
    assert "anyOf" in s["properties"]["maybe"]


def test_strict_schema_does_not_touch_field_named_like_keyword():
    class M(BaseModel):
        default: int
        title: str

    s = to_strict_schema(M.model_json_schema())
    assert set(s["properties"]) == {"default", "title"} and s["required"] == ["default", "title"]


def test_strict_schema_oneof_and_open_object():
    one = {"oneOf": [{"type": "string"}, {"type": "null"}]}
    s = to_strict_schema({"type": "object", "properties": {"a": one}})
    assert "anyOf" in s["properties"]["a"] and "oneOf" not in s["properties"]["a"]
    with pytest.raises(ValueError):
        to_strict_schema({"type": "object", "additionalProperties": {"type": "string"}})
    c = client_with(FakeSDK(ok_response()))
    with pytest.raises(LLMTransportError):
        call(c, schema={"type": "object", "additionalProperties": {"type": "string"}})


def test_no_token_cap_omits_param():
    sdk = FakeSDK(ok_response())
    client_with(sdk).complete("s", "u", json_schema={"type": "object"}, timeout_sec=5, max_output_tokens=None)
    assert "max_output_tokens" not in sdk.calls[0]


def test_incomplete_is_transport_error():
    r = ok_response(status="incomplete", incomplete_details=NS(reason="max_output_tokens"), output_text="")
    with pytest.raises(LLMTransportError, match="max_output_tokens"):
        call(client_with(FakeSDK(r)))


def test_refusal_is_transport_error():
    r = ok_response(output=[NS(type="message", content=[NS(type="refusal", refusal="no")])], output_text="")
    with pytest.raises(LLMTransportError, match="거절"):
        call(client_with(FakeSDK(r)))


def test_failed_and_empty_are_transport_errors():
    with pytest.raises(LLMTransportError):
        call(client_with(FakeSDK(ok_response(status="failed"))))
    with pytest.raises(LLMTransportError):
        call(client_with(FakeSDK(ok_response(text=""))))


def test_provider_errors_become_transport_errors_without_secrets():
    req = httpx.Request("POST", "https://api.openai.com/v1/responses")
    status_err = openai.AuthenticationError(
        f"Incorrect API key provided: {SECRET}", response=httpx.Response(401, request=req), body=None
    )
    for err in (status_err, openai.APIConnectionError(request=req), openai.APITimeoutError(request=req)):
        with pytest.raises(LLMTransportError) as ei:
            call(client_with(FakeSDK(err)))
        assert SECRET not in str(ei.value)
        assert ei.value.__cause__ is None and ei.value.__suppress_context__
    with pytest.raises(LLMTransportError, match="401"):
        call(client_with(FakeSDK(status_err)))


def test_unexpected_exception_message_is_not_leaked():
    with pytest.raises(LLMTransportError) as ei:
        call(client_with(FakeSDK(RuntimeError(SECRET))))
    assert SECRET not in str(ei.value)


def test_total_deadline_closes_connection():
    sdk = FakeSDK(ok_response(), delay=0.5)
    started = time.monotonic()
    with pytest.raises(LLMTransportError, match="안에 오지 않았다"):
        call(client_with(sdk), timeout=0.1)
    assert time.monotonic() - started < 0.4
    assert sdk.closed == 1


def test_default_sdk_has_retries_off_and_timeout(monkeypatch):
    made = {}

    class Spy:
        def __init__(self, **kw):
            made.update(kw)
            self.responses = NS(create=lambda **k: ok_response())

        def close(self):
            pass

    monkeypatch.setattr(openai, "OpenAI", Spy)
    call(OpenAIClient("m", SECRET), timeout=9)
    assert made == {"api_key": SECRET, "max_retries": 0, "timeout": 9}


def test_complete_json_retries_only_transport(monkeypatch):
    class P(BaseModel):
        n: int

    sdk = FakeSDK(openai.APIConnectionError(request=httpx.Request("POST", "https://x")))
    out = complete_json("s", "u", P, client=client_with(sdk))
    assert isinstance(out, LLMError) and out.kind == "transport"
    assert len(sdk.calls) == 1 + int(rules()["llm_transport_retries"])


def test_get_client_selection(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "")
    assert isinstance(get_client(), FakeLLMClient)
    monkeypatch.setenv("LLM_MODEL", "fake")
    assert isinstance(get_client(), FakeLLMClient)
    monkeypatch.setenv("LLM_MODEL", "some-model")
    monkeypatch.setenv("LLM_API_KEY", "")
    got = get_client()
    assert isinstance(got, LLMError) and got.kind == "config"
    monkeypatch.setenv("LLM_API_KEY", SECRET)
    assert isinstance(get_client(), OpenAIClient)


@pytest.mark.live
def test_live_openai_roundtrip(capsys):
    # autouse 픽스처가 LLM_API_KEY를 비우므로 .env 값을 직접 읽는다 (환경변수는 값이 있을 때만 덮어씀)
    env = dict(dotenv_values(REPO_ROOT / ".env"))
    env.update({k: v for k, v in os.environ.items() if k.startswith("LLM_") and v})
    model, key = (env.get("LLM_MODEL") or "").strip(), (env.get("LLM_API_KEY") or "").strip()
    if not model or model == "fake" or not key:
        pytest.skip("LLM_MODEL / LLM_API_KEY 값이 .env에 없다")

    class Pong(BaseModel):
        word: str
        n: int

    c = OpenAIClient(model, key)
    started = time.monotonic()
    raw = c.complete(
        "JSON으로만 답한다.",
        '{"word": "pong", "n": 3} 와 같은 모양으로 word는 "pong", n은 3으로 답해라.',
        json_schema=Pong.model_json_schema(),
        timeout_sec=60,
        max_output_tokens=2000,
    )
    elapsed = time.monotonic() - started
    assert Pong.model_validate_json(raw).n == 3
    with capsys.disabled():
        print(f"\nLIVE seconds={elapsed:.2f} usage={c.last_usage}")
