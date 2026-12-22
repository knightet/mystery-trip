"""사진 판정(app.agent.photo) 테스트. 네트워크 없이 가짜 LLM으로 돈다.

live 1개만 실제 호출 (`-m live`로만 실행)."""

import base64
import json
import logging
import os
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from dotenv import dotenv_values

from app.agent import photo as photo_mod
from app.agent.llm import FakeLLMClient, LLMError, LLMImage, LLMTransportError, complete_json
from app.agent.openai_client import OpenAIClient
from app.agent.photo import PhotoVerdict, judge_photo
from app.config import rules
from app.errors import ApiError
from app.paths import REPO_ROOT
from app.services.photo import Photo, judge

# 사진 바이트 대신 쓰는 표식. 어디에도 나오면 안 된다.
MARK = b"\xff\xd8\xff\xe0PHOTO-SECRET-BYTES-0123456789"
MARK_B64 = base64.b64encode(MARK).decode()
QUESTION = "대표 메뉴를 들고 간판 앞에서 인증샷"


def verdict(v, reason="간판과 음식이 보인다"):
    return json.dumps({"verdict": v, "reason": reason}, ensure_ascii=False)


def run(responses, lang="ko", **kw):
    fake = FakeLLMClient(responses=list(responses))
    out = judge_photo(MARK, "image/jpeg", QUESTION, lang, client=fake, **kw)
    return out, fake


def test_pass_and_fail():
    out, fake = run([verdict("yes")])
    assert out == PhotoVerdict(passed=True, reason_ko="간판과 음식이 보인다", reason_en=None)
    out, _ = run([verdict("no", "간판이 안 보인다")])
    assert out == PhotoVerdict(passed=False, reason_ko="간판이 안 보인다", reason_en=None)
    call = fake.calls[0]
    assert QUESTION in call["user"] and "언어: ko" in call["user"]
    assert isinstance(call["image"], LLMImage) and call["image"].data == MARK


def test_english_reason_only_in_requested_language():
    out, fake = run([verdict("yes", "A sign and food are visible.")], lang="en")
    assert out == PhotoVerdict(passed=True, reason_ko=None, reason_en="A sign and food are visible.")
    assert "언어: en" in fake.calls[0]["user"]


def test_unclear_is_error_without_passed():
    out, _ = run([verdict("unclear", "너무 어둡다")])
    assert isinstance(out, LLMError) and out.kind == "unclear"
    assert not hasattr(out, "passed")


def test_bad_answers_are_errors_without_raw():
    for raw in ("not json", json.dumps({"verdict": "maybe", "reason": "x"}), json.dumps({"reason": "x"})):
        out, _ = run([raw])
        assert isinstance(out, LLMError) and out.kind in ("json", "schema")
        assert out.raw is None and not hasattr(out, "passed")


def test_transport_failure_and_timeout_are_errors():
    out, fake = run([LLMTransportError("OpenAI 요청 시간 초과"), LLMTransportError("OpenAI 요청 시간 초과")])
    assert isinstance(out, LLMError) and out.kind == "transport" and not hasattr(out, "passed")
    assert len(fake.calls) == 1 + int(rules()["llm_transport_retries"])


def test_retry_after_transport_error_can_pass():
    out, fake = run([LLMTransportError("연결 실패"), verdict("yes")])
    assert isinstance(out, PhotoVerdict) and out.passed is True and len(fake.calls) == 2


def test_no_client_or_key_is_error(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "some-model")
    monkeypatch.setenv("LLM_API_KEY", "")
    out = judge_photo(MARK, "image/jpeg", QUESTION, "ko")
    assert isinstance(out, LLMError) and out.kind == "config"
    monkeypatch.setenv("LLM_MODEL", "")
    out = judge_photo(MARK, "image/jpeg", QUESTION, "ko")  # 준비된 답 없는 가짜
    assert isinstance(out, LLMError) and not hasattr(out, "passed")


def test_bad_input_is_error_without_calling_llm():
    fake = FakeLLMClient(responses=[verdict("yes")])
    for args in ((b"", "image/jpeg", QUESTION), (MARK, "image/gif", QUESTION), (MARK, "image/png", "  ")):
        out = judge_photo(*args, "ko", client=fake)
        assert isinstance(out, LLMError) and out.kind == "config"
    assert fake.calls == []


def test_unknown_lang_falls_back_to_ko():
    out, fake = run([verdict("yes")], lang="fr")
    assert out.reason_ko and out.reason_en is None and "언어: ko" in fake.calls[0]["user"]


def test_time_budget_ends_before_timeout():
    """각 호출에 주는 시간은 마감(photo_judge_timeout_sec - 여유)을 넘지 않고, 재시도는 남은 시간만 받는다."""
    total = float(rules()["photo_judge_timeout_sec"])
    margin = photo_mod.photo_limits()["photo_deadline_margin_sec"]
    out, fake = run([LLMTransportError("연결 실패"), verdict("yes")])
    first, second = (c["timeout_sec"] for c in fake.calls)
    assert isinstance(out, PhotoVerdict)
    assert first <= total - margin < total and second <= first


def test_no_time_left_does_not_call():
    out, fake = run([verdict("yes")], timeout_sec=1)  # 여유를 빼면 호출할 시간이 없다
    assert isinstance(out, LLMError) and out.kind == "transport" and fake.calls == []


def test_slow_provider_gives_up_inside_deadline(monkeypatch):
    """제공자가 마감까지 안 오면 마감 안에 LLMError (실제 OpenAIClient의 전체 마감 사용)."""
    monkeypatch.setitem(rules(), "photo_deadline_margin_sec", 0.5)
    monkeypatch.setitem(rules(), "photo_min_call_sec", 0.1)

    class Slow:
        responses = NS(create=lambda **kw: time.sleep(2))

        def close(self):
            pass

    c = OpenAIClient("m", "sk-x", sdk_factory=lambda t: Slow())
    started = time.monotonic()
    out = judge_photo(MARK, "image/png", QUESTION, "ko", client=c, timeout_sec=1.0)
    assert isinstance(out, LLMError) and out.kind == "transport"
    assert time.monotonic() - started < 1.0


# ---------- 서버 judge()에 끼워 본다 ----------


def server_judge(fn):
    return judge(fn, Photo(MARK, "image/jpeg"), QUESTION, "ko", timeout=5)


def make_fn(responses):
    fake = FakeLLMClient(responses=list(responses))
    return lambda p, ct, q, lang: judge_photo(p, ct, q, lang, client=fake)


def test_server_judge_pass_and_fail():
    assert server_judge(make_fn([verdict("yes")])) is True
    assert server_judge(make_fn([verdict("no", "안 보인다")])) is False


@pytest.mark.parametrize(
    "responses",
    [
        [verdict("unclear")],
        [LLMTransportError("시간 초과"), LLMTransportError("시간 초과")],
        ["not json"],
    ],
)
def test_server_judge_errors_become_photo_judge_failed(responses):
    with pytest.raises(ApiError) as ei:
        server_judge(make_fn(responses))
    assert ei.value.code == "PHOTO_JUDGE_FAILED"


# ---------- 이미지 보내기 ----------


class FakeSDK:
    def __init__(self, result=None):
        self.result, self.calls = result, []
        self.responses = NS(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

    def close(self):
        pass


def ok_response(text):
    return NS(status="completed", output=[NS(type="message", content=[])], output_text=text, usage=None)


def test_openai_sends_image_as_base64_data_url_with_store_false():
    sdk = FakeSDK(ok_response(verdict("yes")))
    c = OpenAIClient("some-model", "sk-x", sdk_factory=lambda t: sdk)
    out = judge_photo(MARK, "image/jpeg", QUESTION, "ko", client=c)
    assert isinstance(out, PhotoVerdict) and out.passed
    kw = sdk.calls[0]
    assert kw["store"] is False
    msg = kw["input"][0]
    assert msg["role"] == "user"
    text_part, image_part = msg["content"]
    assert text_part["type"] == "input_text" and QUESTION in text_part["text"]
    assert image_part == {"type": "input_image", "image_url": f"data:image/jpeg;base64,{MARK_B64}"}
    assert "file_id" not in str(kw)


def test_openai_without_image_is_unchanged():
    sdk = FakeSDK(ok_response('{"n": 1}'))
    c = OpenAIClient("some-model", "sk-x", sdk_factory=lambda t: sdk)
    c.complete("sys", "usr", json_schema={"type": "object"}, timeout_sec=5, max_output_tokens=10)
    kw = sdk.calls[0]
    assert kw["input"] == "usr" and kw["store"] is False


def test_complete_json_without_image_calls_client_as_before():
    """image를 모르는 예전 모양의 클라이언트도 이미지가 없으면 그대로 돈다."""
    seen = {}

    class Old:
        def complete(self, system, user, *, json_schema, timeout_sec, max_output_tokens):
            seen["ok"] = True
            return '{"verdict": "yes", "reason": "r"}'

    out = complete_json("s", "u", photo_mod.PhotoCheckOutput, client=Old())
    assert out.verdict == "yes" and seen == {"ok": True}
    fake = FakeLLMClient(responses=['{"verdict": "no"}'])
    complete_json("s", "u", photo_mod.PhotoCheckOutput, client=fake)
    assert "image" not in fake.calls[0]


# ---------- 형식 안 맞는 답의 글이 오류·로그에 안 나온다 ----------

ANSWER_TEXT = "MODEL-ANSWER-TEXT-사진에는 빨간 모자를 쓴 사람이 보입니다"


def test_malformed_answer_text_is_not_in_error_or_log(caplog):
    caplog.set_level(logging.DEBUG)
    bad = [
        ANSWER_TEXT,  # JSON 아님
        json.dumps({"verdict": ANSWER_TEXT, "reason": ANSWER_TEXT}, ensure_ascii=False),  # 스키마 다름
        json.dumps({"reason": ANSWER_TEXT}, ensure_ascii=False),
        '{"verdict": "yes", "reason": "' + ANSWER_TEXT,  # 잘린 JSON
    ]
    for raw in bad:
        out, _ = run([raw])
        assert isinstance(out, LLMError) and out.kind in ("json", "schema")
        assert out.raw is None and "MODEL-ANSWER-TEXT" not in repr(out) and "빨간 모자" not in repr(out)
    assert "MODEL-ANSWER-TEXT" not in caplog.text and "빨간 모자" not in caplog.text


def test_complete_json_without_image_keeps_detailed_errors():
    """이미지가 없는 호출은 예전처럼 원문(raw)과 자세한 문장을 남긴다."""
    out = complete_json("s", "u", photo_mod.PhotoCheckOutput, client=FakeLLMClient(responses=[ANSWER_TEXT]))
    assert out.kind == "json" and out.raw == ANSWER_TEXT and out.message.startswith("JSON이 아니다: ")
    bad = json.dumps({"verdict": "maybe"})
    out = complete_json("s", "u", photo_mod.PhotoCheckOutput, client=FakeLLMClient(responses=[bad]))
    assert out.kind == "schema" and out.raw == bad and "verdict" in out.message


# ---------- 사진 내용이 새지 않는다 ----------


def leaked(text: str) -> bool:
    return MARK_B64 in text or MARK.decode("latin-1") in text or "PHOTO-SECRET" in text


def test_photo_does_not_leak_into_errors_logs_or_repr(caplog):
    caplog.set_level(logging.DEBUG)
    img = LLMImage(MARK, "image/jpeg")
    assert not leaked(repr(img)) and "bytes" in repr(img)

    def j(client):
        return judge_photo(MARK, "image/jpeg", QUESTION, "ko", client=client)

    sdk_err = FakeSDK(RuntimeError(f"boom {MARK_B64} {MARK!r}"))  # 제공자가 요청 내용을 오류에 담아도
    outs = [
        j(OpenAIClient("m", "k", sdk_factory=lambda t: sdk_err)),
        j(FakeLLMClient(responses=["not json"])),
        j(FakeLLMClient(responses=[verdict("unclear")])),
        j(FakeLLMClient(responses=[RuntimeError(MARK_B64)])),
    ]
    fake = FakeLLMClient(responses=[verdict("yes"), verdict("yes")])
    j(fake)
    for out in outs:
        assert isinstance(out, LLMError)
        assert not leaked(repr(out)) and out.raw is None
    assert not leaked(repr(fake.calls)) and not leaked(caplog.text)
    assert not leaked(repr(j(fake)))


def test_photo_is_not_written_to_disk(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    run([verdict("yes")])
    assert list(tmp_path.iterdir()) == []


# ---------- live ----------


def _live_env():
    env = dict(dotenv_values(REPO_ROOT / ".env"))
    env.update({k: v for k, v in os.environ.items() if k.startswith(("LLM_", "PHOTO_LIVE_")) and v})
    return env


@pytest.mark.live
def test_live_photo_ok_and_ng(capsys):
    """PHOTO_LIVE_OK(맞는 사진)·PHOTO_LIVE_NG(아닌 사진) 경로, PHOTO_LIVE_QUESTION 질문. 없으면 건너뜀."""
    env = _live_env()
    ok_path, ng_path = env.get("PHOTO_LIVE_OK"), env.get("PHOTO_LIVE_NG")
    question = (env.get("PHOTO_LIVE_QUESTION") or "").strip()
    model, key = (env.get("LLM_MODEL") or "").strip(), (env.get("LLM_API_KEY") or "").strip()
    if not (ok_path and ng_path and question):
        pytest.skip("PHOTO_LIVE_OK / PHOTO_LIVE_NG / PHOTO_LIVE_QUESTION이 없다")
    if not model or model == "fake" or not key:
        pytest.skip("LLM_MODEL / LLM_API_KEY 값이 없다")

    def kind(data: bytes) -> str:
        return "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"

    c = OpenAIClient(model, key)
    results = {}
    for name, path in (("ok", ok_path), ("ng", ng_path)):
        data = Path(path).read_bytes()
        started = time.monotonic()
        out = judge_photo(data, kind(data), question, "ko", client=c)
        results[name] = (out, time.monotonic() - started)
    with capsys.disabled():  # 사진·질문은 찍지 않는다
        for name, (out, sec) in results.items():
            shown = f"passed={out.passed}" if isinstance(out, PhotoVerdict) else f"error={out.kind}"
            print(f"\nLIVE {name}: {shown} seconds={sec:.2f}")
    assert isinstance(results["ok"][0], PhotoVerdict) and results["ok"][0].passed is True
    assert isinstance(results["ng"][0], PhotoVerdict) and results["ng"][0].passed is False


def test_photo_limits_come_from_rules_json():
    assert set(photo_mod.PHOTO_LIMIT_KEYS) <= set(rules())
    assert photo_mod.photo_limits() == {"photo_deadline_margin_sec": 3.0, "photo_min_call_sec": 2.0}
