"""사진 미션 판정 (A6-1, prompts/photo_check.v1.md, tags-missions 스킬).

서버(app/services/photo.py)가 부르는 함수는 하나다:

    judge_photo(photo: bytes, content_type: str, question: str, lang: str) -> PhotoVerdict | LLMError

- 성공하면 PhotoVerdict(passed: bool, reason_ko, reason_en). 이유는 요청 lang 한 언어만 채우고 다른 쪽은 None.
- 애매함(unclear)·시간 초과·오류·거절·형식 오류는 LLMError를 돌려준다. LLMError에는 passed가 없다.
  passed=False·None이 있는 값이나 dict는 돌려주지 않는다 (서버가 실패로 채점한다). 예외도 밖으로 내지 않는다.
- 사진은 이 함수 안에서만 쓴다. 파일·로그·DB에 남기지 않고, 오류 문장·repr·LLMError.raw에도 넣지 않는다.
- 시간: 재시도까지 합쳐 rules.json photo_judge_timeout_sec보다 photo_deadline_margin_sec초 일찍 끝난다
  (여유 값은 PHOTO_LIMIT_DEFAULTS 한 곳).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, replace
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.agent.llm import (
    LLMClient,
    LLMError,
    LLMImage,
    LLMTransportError,
    complete_json,
    get_client,
)
from app.agent.prompt import fill, load_templates, unresolved_names
from app.config import rules

log = logging.getLogger(__name__)

PROMPT_FILE = "photo_check.v1.md"
PROMPT_VERSION = "v1"
CONTENT_TYPES = ("image/jpeg", "image/png")
LANGS = ("ko", "en")

# rules.json에 아직 없는 숫자는 여기 한 곳에 모은다 (키 추가는 다른 담당자에게 요청).
# 같은 이름의 키가 rules.json에 생기면 그 값이 우선한다.
PHOTO_LIMIT_DEFAULTS = {
    "photo_deadline_margin_sec": 3,  # photo_judge_timeout_sec 앞에 남겨 둘 여유 (서버가 결과를 버리지 않게)
    "photo_min_call_sec": 2,  # 호출 한 번에 줄 수 있는 최소 시간. 이보다 적으면 다시 부르지 않는다
}


def photo_limits() -> dict[str, float]:
    r = rules()
    return {k: float(r.get(k, v)) for k, v in PHOTO_LIMIT_DEFAULTS.items()}


@dataclass(frozen=True)
class PhotoVerdict:
    passed: bool
    reason_ko: str | None = None
    reason_en: str | None = None


class PhotoCheckOutput(BaseModel):
    """LLM 답 모양 (agent_io 계약이 아니라 이 프롬프트의 출력 형식)."""

    model_config = ConfigDict(extra="ignore")

    verdict: Literal["yes", "no", "unclear"]
    reason: str = ""


class _Budgeted:
    """호출마다 남은 시간(마감까지)만 주는 껍데기. 재시도까지 합쳐 마감을 넘지 않는다."""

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
            raise LLMTransportError("사진 판정 시간이 모자란다")
        return self._inner.complete(
            system,
            user,
            json_schema=json_schema,
            timeout_sec=left,
            max_output_tokens=max_output_tokens,
            image=image,
        )


def _fail(kind: str, message: str) -> LLMError:
    return LLMError(kind=kind, message=message)  # type: ignore[arg-type]


def judge_photo(
    photo: bytes,
    content_type: str,
    question: str,
    lang: str = "ko",
    *,
    client: LLMClient | None = None,
    timeout_sec: float | None = None,
) -> PhotoVerdict | LLMError:
    """사진이 질문의 대상을 보여 주는지 판정한다. 모듈 머리말의 설명을 본다. 예외는 밖으로 내지 않는다.

    client·timeout_sec은 테스트용이다. timeout_sec이 없으면 rules.json photo_judge_timeout_sec을 쓴다.
    """
    started = time.monotonic()
    try:
        return _judge(photo, content_type, question, lang, client, timeout_sec, started)
    except Exception as e:  # 오류 문장에 사진이 섞이지 않게 종류만 남긴다
        log.warning("사진 판정 오류: %s", type(e).__name__)
        return _fail("transport", f"사진 판정 중 오류 ({type(e).__name__})")


def _judge(
    photo: bytes,
    content_type: str,
    question: str,
    lang: str,
    client: LLMClient | None,
    timeout_sec: float | None,
    started: float,
) -> PhotoVerdict | LLMError:
    if not photo:
        return _fail("config", "사진이 비어 있다")
    if content_type not in CONTENT_TYPES:
        return _fail("config", f"지원하지 않는 사진 형식이다: {content_type}")
    question = (question or "").strip()
    if not question:
        return _fail("config", "판정 질문이 비어 있다")
    lang = lang if lang in LANGS else "ko"

    total = float(timeout_sec if timeout_sec is not None else rules()["photo_judge_timeout_sec"])
    lim = photo_limits()
    deadline = started + total - lim["photo_deadline_margin_sec"]
    if deadline - time.monotonic() < lim["photo_min_call_sec"]:
        return _fail("transport", "사진 판정 시간이 모자란다")

    if client is None:
        made = get_client()
        if isinstance(made, LLMError):
            return made
        client = made

    system_tpl, user_tpl = load_templates(PROMPT_FILE)
    values = {"lang": lang, "question": question}
    system, user = fill(system_tpl, values), fill(user_tpl, values)
    left = unresolved_names(system, user)
    if left:  # 채우지 못한 자리가 있으면 지어내지 않고 건너뛰기에 맡긴다
        log.warning("사진 판정 프롬프트 자리를 채우지 못했다: %s", ", ".join(left))
        return _fail("config", "사진 판정 프롬프트 자리를 채우지 못했다")

    budget = _Budgeted(client, deadline, lim["photo_min_call_sec"])
    out = complete_json(
        system,
        user,
        PhotoCheckOutput,
        client=budget,
        timeout_sec=total,
        image=LLMImage(photo, content_type),
    )
    if isinstance(out, LLMError):
        log.warning("사진 판정 LLM 실패(%s): %s", out.kind, out.message)
        return replace(out, raw=None)  # 답 원문도 남기지 않는다
    if out.verdict == "unclear":
        log.info("사진 판정 애매함")
        return _fail("unclear", "사진만으로 판정하기 애매하다")
    reason = out.reason.strip() or None
    return PhotoVerdict(
        passed=out.verdict == "yes",
        reason_ko=reason if lang == "ko" else None,
        reason_en=reason if lang == "en" else None,
    )
