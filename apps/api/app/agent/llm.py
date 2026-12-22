"""LLM 연결. complete_json(system, user, schema) 하나로만 부른다.

- 모델 이름은 코드에 쓰지 않는다. LLM_MODEL, LLM_API_KEY(서버 .env)로만 받는다.
- 제공자는 OpenAI GPT-6 Luna (안건 1, 12/22). 구현은 openai_client.py의 OpenAIClient, get_client()가 고른다.
  LLM_MODEL이 비었거나 'fake'면 FakeLLMClient(테스트용). 실제 모델이면 LLM_API_KEY도 필요하다.
- 타임아웃은 rules.json generate_timeout_sec (마감 deadline을 주면 course_call_timeout_sec),
  출력 토큰 상한은 환경변수 LLM_MAX_OUTPUT_TOKENS.
- 스키마와 다른 답은 예외 대신 LLMError 값으로 돌려준다.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from app.config import rules

T = TypeVar("T", bound=BaseModel)

ErrorKind = Literal["config", "transport", "json", "schema", "unclear"]


@dataclass(frozen=True)
class LLMImage:
    """LLM에 같이 보내는 사진 한 장 (메모리에만 있다). repr·로그에는 바이트가 나오지 않는다."""

    data: bytes = field(repr=False)
    content_type: str

    def __repr__(self) -> str:
        return f"LLMImage({self.content_type}, {len(self.data)} bytes)"


@dataclass(frozen=True)
class LLMError:
    """complete_json이 실패했을 때 예외 대신 돌려주는 값."""

    kind: ErrorKind
    message: str
    raw: str | None = None
    attempts: int = 0


class LLMTransportError(Exception):
    """제공자 호출 실패(네트워크·시간 초과·제공자 오류). 클라이언트 구현이 낸다."""


class LLMClient(Protocol):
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
        """답 원문(JSON 문자열)을 돌려준다. 실패하면 LLMTransportError. image는 사진 판정에서만 쓴다."""
        ...


@dataclass
class FakeLLMClient:
    """네트워크 없는 가짜. responses를 차례로 돌려주고(Exception이면 던짐), 없으면 responder를 부른다."""

    responses: list[str | Exception] = field(default_factory=list)
    responder: Callable[[str, str], str] | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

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
        call: dict[str, Any] = {
            "system": system,
            "user": user,
            "json_schema": json_schema,
            "timeout_sec": timeout_sec,
            "max_output_tokens": max_output_tokens,
        }
        if image is not None:  # 이미지가 없을 때의 기록 모양은 그대로
            call["image"] = image
        self.calls.append(call)
        if self.responses:
            item = self.responses.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        if self.responder is not None:
            return self.responder(system, user)
        raise LLMTransportError("가짜 LLM에 준비된 답이 없다")


def get_client() -> LLMClient | LLMError:
    """환경변수로 클라이언트를 고른다. LLM_MODEL이 비었거나 'fake'면 가짜(준비된 답 없음).

    그 밖의 모델이면 OpenAIClient. LLM_API_KEY가 비어 있으면 config 오류 (키 값은 오류 문장에 쓰지 않는다).
    """
    model = os.getenv("LLM_MODEL", "").strip()
    if model in ("", "fake"):
        return FakeLLMClient()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    if not api_key:
        return LLMError(kind="config", message="LLM_API_KEY가 비어 있다")
    from app.agent.openai_client import OpenAIClient  # 순환 import를 피해 여기서 부른다

    return OpenAIClient(model, api_key)


def max_output_tokens() -> int | LLMError:
    """LLM_MAX_OUTPUT_TOKENS(양의 정수). 비었거나 숫자가 아니면 config 오류 (상한 없음은 허용하지 않는다)."""
    raw = os.getenv("LLM_MAX_OUTPUT_TOKENS", "").strip()
    if not raw:
        msg = "LLM_MAX_OUTPUT_TOKENS가 비어 있다 (출력 토큰 상한이 필요하다)"
        return LLMError(kind="config", message=msg)
    try:
        value = int(raw)
    except ValueError:
        return LLMError(kind="config", message="LLM_MAX_OUTPUT_TOKENS가 숫자가 아니다")
    if value <= 0:
        return LLMError(kind="config", message="LLM_MAX_OUTPUT_TOKENS는 1 이상이어야 한다")
    return value


_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)


def _parse_json(text: str) -> Any:
    body = text.strip()
    m = _FENCE.match(body)
    if m:
        body = m.group(1)
    return json.loads(body)


def time_for_call(deadline: float | None) -> bool:
    """코스 LLM 호출을 한 번 더 할 시간이 남았나 (rules.json course_min_call_sec). 마감이 없으면 늘 참."""
    return deadline is None or deadline - time.monotonic() >= float(rules()["course_min_call_sec"])


def complete_json(
    system: str,
    user: str,
    schema: type[T],
    *,
    client: LLMClient | None = None,
    timeout_sec: float | None = None,
    image: LLMImage | None = None,
    deadline: float | None = None,
) -> T | LLMError:
    """LLM에 묻고 schema(pydantic 모델)로 검사한 값을 돌려준다. 실패는 예외가 아니라 LLMError.

    timeout_sec은 호출 한 번의 제한이라 재시도까지 합치면 최대 (1 + llm_transport_retries)배가 든다.
    deadline(time.monotonic 기준)을 주면 호출마다 남은 시간을 넘지 않게 줄이고, 남은 시간이
    course_min_call_sec보다 적으면 다시 부르지 않는다. 첫 호출은 늘 한다. timeout_sec이 없으면
    course_call_timeout_sec을 쓴다 (코스 고르기: 호출 하나가 멈춰도 다시 부를 시간을 남긴다).
    네트워크·시간 초과(LLMTransportError)만 rules.json llm_transport_retries번 다시 부른다.
    JSON 아님·스키마 불일치는 바로 LLMError로 돌려준다. 형식 오류 재요청은 compose_plans(max_retries)만 센다.
    """
    if client is None:
        made = get_client()
        if isinstance(made, LLMError):
            return made
        client = made

    tokens = max_output_tokens()
    if isinstance(tokens, LLMError):
        return tokens
    if timeout_sec is None:  # 없으면 rules.json 값
        key = "generate_timeout_sec" if deadline is None else "course_call_timeout_sec"
        timeout_sec = float(rules()[key])
    json_schema = schema.model_json_schema()

    last = LLMError(kind="transport", message="호출하지 못했다")
    for attempt in range(1, 1 + 1 + int(rules()["llm_transport_retries"])):
        call_timeout = timeout_sec
        if deadline is not None:
            if attempt > 1 and not time_for_call(deadline):
                break
            left = max(deadline - time.monotonic(), float(rules()["course_min_call_sec"]))
            call_timeout = min(timeout_sec, left)
        try:
            extra = {} if image is None else {"image": image}  # 이미지가 없으면 호출 모양은 예전과 같다
            raw = client.complete(
                system,
                user,
                json_schema=json_schema,
                timeout_sec=call_timeout,
                max_output_tokens=tokens,
                **extra,
            )
        except LLMTransportError as e:
            last = LLMError(kind="transport", message=str(e), attempts=attempt)
            continue
        try:
            data = _parse_json(raw)
        except ValueError as e:
            if image is not None:  # 사진 호출은 모델 답의 글이 오류에 들어가지 않게 종류만 남긴다
                return LLMError(kind="json", message="JSON이 아니다", attempts=attempt)
            return LLMError(kind="json", message=f"JSON이 아니다: {e}", raw=raw, attempts=attempt)
        try:
            return schema.model_validate(data)
        except ValidationError as e:
            if image is not None:
                return LLMError(kind="schema", message="스키마와 다르다", attempts=attempt)
            return LLMError(kind="schema", message=_short(e), raw=raw, attempts=attempt)
    return last


def _short(e: ValidationError) -> str:
    parts = [f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()[:5]]
    return "스키마와 다르다 — " + "; ".join(parts)
