"""여행자의 말 알아듣기 (A10, prompts/trip_chat.v2.md, decisions.md '대화로 일정 바꾸기').

서버(app/services/trip_change.py)가 부르는 함수는 하나다:

    understand_chat(view: ChatView) -> ChatIntent | LLMError

- 말을 ChatIntent로 정리만 한다. 장소를 고르거나 시각·돈을 계산하지 않는다.
- AI가 보는 것은 ChatView가 전부다. 숨긴 장소의 이름·좌표·place_id는 ChatView에 칸 자체가 없다.
- 시간 초과·오류·형식 오류는 LLMError로 돌려준다. 예외를 밖으로 내지 않는다.
- 여행자의 글, 지난 대화, echo, 답 원문은 로그·파일·DB·오류 문장에 남기지 않는다 (LLMError.raw도 지운다).
- 시간: 재시도까지 합쳐 rules.json chat_timeout_sec보다 chat_deadline_margin_sec초 일찍 끝난다.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import replace
from typing import Any

from agent_io import ChatIntent, ChatView

from app.agent.llm import LLMClient, LLMError, LLMImage, LLMTransportError, complete_json, get_client
from app.agent.prompt import fill, load_templates, unresolved_names
from app.config import enabled_categories, rules

log = logging.getLogger(__name__)

PROMPT_FILE = "trip_chat.v2.md"
PROMPT_VERSION = "v2"


class _Budgeted:
    """호출마다 남은 시간(마감까지)만 주는 껍데기 (photo.py와 같다). 재시도까지 합쳐 마감을 넘지 않는다."""

    def __init__(self, inner: LLMClient, deadline: float, min_call: float) -> None:
        self._inner, self._deadline, self._min_call = inner, deadline, min_call

    def complete(
        self,
        system: str,
        user: str,
        *,
        json_schema: dict[str, Any],
        timeout_sec: float,
        max_output_tokens: int | None,
        image: LLMImage | None = None,
    ) -> str:
        left = self._deadline - time.monotonic()
        if left < self._min_call:
            raise LLMTransportError("말을 알아들을 시간이 모자란다")
        return self._inner.complete(
            system, user, json_schema=json_schema, timeout_sec=left, max_output_tokens=max_output_tokens
        )


def _fail(kind: str, message: str) -> LLMError:
    return LLMError(kind=kind, message=message)  # type: ignore[arg-type]


def understand_chat(
    view: ChatView, *, client: LLMClient | None = None, timeout_sec: float | None = None
) -> ChatIntent | LLMError:
    """여행자의 말을 정리한다. 모듈 머리말의 설명을 본다. client·timeout_sec은 테스트용이다."""
    started = time.monotonic()
    try:
        return _understand(view, client, timeout_sec, started)
    except Exception as e:  # 오류 문장에 여행자의 글이 섞이지 않게 종류만 남긴다
        log.warning("대화 이해 오류: %s", type(e).__name__)
        return _fail("transport", f"대화 이해 중 오류 ({type(e).__name__})")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _understand(
    view: ChatView, client: LLMClient | None, timeout_sec: float | None, started: float
) -> ChatIntent | LLMError:
    r = rules()
    total = float(timeout_sec if timeout_sec is not None else r["chat_timeout_sec"])
    deadline = started + total - float(r["chat_deadline_margin_sec"])
    min_call = float(r["chat_min_call_sec"])
    if deadline - time.monotonic() < min_call:
        return _fail("transport", "말을 알아들을 시간이 모자란다")

    if client is None:
        made = get_client()
        if isinstance(made, LLMError):
            return made
        client = made

    values = {
        "lang": view.lang,
        "reveal_mode": view.reveal_mode,
        "categories": ", ".join(enabled_categories()),
        "echo_max": str(r["chat_echo_max_chars"]),
        "steps_json": _json([s.model_dump(exclude_none=True) for s in view.steps]),
        "history_json": _json([t.model_dump() for t in view.history]),
        "message_json": _json(view.message),
    }
    templates = load_templates(PROMPT_FILE)
    # 여행자의 글에 {{...}}가 있을 수 있어, 채운 뒤가 아니라 채우기 전의 틀에서 자리 이름을 본다
    unknown = [n for n in unresolved_names(*templates) if n not in values]
    if unknown:
        log.warning("대화 프롬프트 자리를 채우지 못했다: %s", ", ".join(unknown))
        return _fail("config", "대화 프롬프트 자리를 채우지 못했다")
    system, user = (fill(t, values) for t in templates)

    out = complete_json(
        system, user, ChatIntent, client=_Budgeted(client, deadline, min_call), timeout_sec=total
    )
    if isinstance(out, LLMError):
        log.warning("대화 이해 LLM 실패(%s)", out.kind)
        return _fail(out.kind, "대화를 이해하지 못했다") if out.raw else replace(out, raw=None)
    return tidy(out, {s.seq for s in view.steps})


def tidy(intent: ChatIntent, ahead: set[int]) -> ChatIntent:
    """AI의 답을 코드로 한 번 더 고친다. ahead는 아직 가지 않은 단계 번호."""
    echo = " ".join(intent.echo.split())[: int(rules()["chat_echo_max_chars"])]
    if intent.kind in ("SECRET", "OFF_TOPIC"):
        return ChatIntent(kind=intent.kind)
    lost = intent.kind == "CHANGE" and (
        intent.action is None or (intent.seq is not None and intent.seq not in ahead)
    )
    if intent.kind == "UNCLEAR" or lost:
        return ChatIntent(kind="UNCLEAR", echo="" if lost else echo)
    known = enabled_categories()
    avoid = [c for c in known if c in intent.avoid_categories]
    want = [c for c in known if c in intent.want_categories and c not in avoid]
    if intent.action == "DROP":  # 빼는 데에는 조건이 없다
        return ChatIntent(kind="CHANGE", action="DROP", seq=intent.seq, echo=echo)
    return intent.model_copy(update={"want_categories": want, "avoid_categories": avoid, "echo": echo})
