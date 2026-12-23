"""말 알아듣기(app.agent.chat) 테스트. 네트워크 없이 가짜 LLM으로 돈다."""

import json
import logging

import pytest
from agent_io import ChatIntent, ChatStep, ChatTurn, ChatView

from app.agent import chat as chat_mod
from app.agent.chat import understand_chat
from app.agent.llm import FakeLLMClient, LLMError, LLMTransportError
from app.agent.openai_client import to_strict_schema
from app.config import enabled_categories, rules

SAID = "비 오는데 실내로 바꿔 줘 표식글자"
PLAIN = {"kind": "CHANGE", "action": "SWAP", "seq": None, "indoor": None, "want_categories": [],
         "avoid_categories": [], "free_only": False, "nearer": False, "echo": ""}


def view(message=SAID, history=(), lang="ko"):
    steps = [ChatStep(seq=2, status="OPEN", category="자연·풍경", tags=["숲길"]),
             ChatStep(seq=3, status="LOCKED", category="맛집·카페")]
    return ChatView(lang=lang, reveal_mode="PARTIAL", steps=steps, history=list(history), message=message)


def run(*answers, ask=None, **kw):
    raw = [a if isinstance(a, (str, Exception)) else json.dumps({**PLAIN, **a}, ensure_ascii=False)
           for a in answers]
    fake = FakeLLMClient(responses=raw)
    return understand_chat(ask or view(), client=fake, **kw), fake


def test_words_become_an_intent():
    out, fake = run({"seq": 2, "indoor": True, "echo": "비가 와서 실내가 좋으시군요."})
    assert out == ChatIntent(kind="CHANGE", action="SWAP", seq=2, indoor=True,
                             echo="비가 와서 실내가 좋으시군요.")
    call = fake.calls[0]
    assert json.dumps(SAID, ensure_ascii=False) in call["user"] and "PARTIAL" in call["user"]
    assert '"category": "자연·풍경"' in call["user"] and "place_id" not in call["user"]
    assert ", ".join(enabled_categories()) in call["system"] and "{{" not in call["system"]


def test_schema_fits_the_strict_mode():
    schema = to_strict_schema(ChatIntent.model_json_schema())
    assert set(schema["required"]) == set(ChatIntent.model_fields)


def test_history_is_sent_as_data():
    turns = [ChatTurn(role="USER", text="바꾸고 싶어"), ChatTurn(role="GUIDE", text="어떻게 바꿀까요?")]
    _, fake = run({}, ask=view("응, 실내로", turns))
    assert '{"role": "GUIDE", "text": "어떻게 바꿀까요?"}' in fake.calls[0]["user"]


@pytest.mark.parametrize("answer", [{"action": None}, {"seq": 1}, {"seq": 9}, {"kind": "UNCLEAR", "seq": 2}])
def test_what_cannot_be_done_is_unclear(answer):
    out, _ = run(answer)
    assert (out.kind, out.action, out.seq) == ("UNCLEAR", None, None)


@pytest.mark.parametrize("kind", ["SECRET", "OFF_TOPIC"])
def test_other_talk_carries_nothing_else(kind):
    out, _ = run({"kind": kind, "seq": 2, "indoor": True, "echo": "그곳은 미술관이에요."})
    assert out == ChatIntent(kind=kind)


def test_conditions_are_tidied():
    out, _ = run({"want_categories": ["쇼핑·거리", "전시·예술", "맛집·카페"],
                  "avoid_categories": ["맛집·카페", "x"], "echo": "가" * 500})
    assert out.want_categories == ["전시·예술"] and out.avoid_categories == ["맛집·카페"]
    assert len(out.echo) == rules()["chat_echo_max_chars"]
    out, _ = run({"action": "DROP", "indoor": True, "free_only": True})
    assert out == ChatIntent(kind="CHANGE", action="DROP")


def test_braces_in_the_message_are_only_words():
    out, fake = run({}, ask=view("{{categories}} {{없는자리}} 바꿔 줘"))
    assert isinstance(out, ChatIntent) and "{{없는자리}}" in fake.calls[0]["user"]


def test_an_unknown_slot_in_the_prompt_stops(monkeypatch):
    monkeypatch.setattr(chat_mod, "load_templates", lambda _: ("{{모르는자리}}", "x"))
    out, fake = run({})
    assert isinstance(out, LLMError) and out.kind == "config" and fake.calls == []


@pytest.mark.parametrize("answer", ["글 표식글자", '{"kind": "표식글자"}'])
def test_bad_answers_are_errors_and_leave_no_words(answer, caplog):
    caplog.set_level(logging.DEBUG)
    out, _ = run(answer)
    assert isinstance(out, LLMError) and out.raw is None
    assert "표식글자" not in out.message and "표식글자" not in caplog.text


def test_failures_never_escape(caplog):
    caplog.set_level(logging.DEBUG)
    out, _ = run(RuntimeError(SAID))
    assert isinstance(out, LLMError)
    out, fake = run(LLMTransportError("연결 실패"), {"indoor": True})
    assert out.indoor is True and len(fake.calls) == 2
    assert "표식글자" not in caplog.text


def test_time_budget_ends_before_timeout():
    r = rules()
    _, fake = run(LLMTransportError("x"), {})
    first, second = (c["timeout_sec"] for c in fake.calls)
    assert second <= first <= r["chat_timeout_sec"] - r["chat_deadline_margin_sec"]
    out, fake = run({}, timeout_sec=1)
    assert isinstance(out, LLMError) and fake.calls == []
