"""LLM 연결. complete_json(system, user, schema) 하나로만 부른다.

- 모델 이름은 코드에 쓰지 않는다. LLM_MODEL, LLM_API_KEY(서버 .env)로만 받는다.
- 안건 1(docs/decisions.md)이 비어 있어 기본안대로 인터페이스(LLMClient)와 가짜 구현(FakeLLMClient)만 있다.
  실제 제공자는 정해지면 LLMClient를 구현한 클래스 하나를 만들고 get_client()에 한 줄 연결한다.
- 타임아웃은 rules.json generate_timeout_sec, 출력 토큰 상한은 환경변수 LLM_MAX_OUTPUT_TOKENS.
- 스키마와 다른 답은 예외 대신 LLMError 값으로 돌려준다.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from app.config import rules

T = TypeVar("T", bound=BaseModel)

ErrorKind = Literal["config", "transport", "json", "schema"]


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
    ) -> str:
        """답 원문(JSON 문자열)을 돌려준다. 실패하면 LLMTransportError."""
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
    ) -> str:
        self.calls.append(
            {
                "system": system,
                "user": user,
                "json_schema": json_schema,
                "timeout_sec": timeout_sec,
                "max_output_tokens": max_output_tokens,
            }
        )
        if self.responses:
            item = self.responses.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        if self.responder is not None:
            return self.responder(system, user)
        raise LLMTransportError("가짜 LLM에 준비된 답이 없다")


def get_client() -> LLMClient | LLMError:
    """환경변수로 클라이언트를 고른다. LLM_MODEL이 비었거나 'fake'면 가짜(준비된 답 없음)."""
    model = os.getenv("LLM_MODEL", "").strip()
    if model in ("", "fake"):
        return FakeLLMClient()
    # 안건 1 결정 대기: 실제 제공자 구현이 아직 없다. 결정 뒤 여기에 한 줄 연결한다.
    msg = "실제 LLM 제공자가 아직 연결되지 않았다 (docs/decisions.md 안건 1)"
    return LLMError(kind="config", message=msg)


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


def complete_json(
    system: str,
    user: str,
    schema: type[T],
    *,
    client: LLMClient | None = None,
    timeout_sec: float | None = None,
) -> T | LLMError:
    """LLM에 묻고 schema(pydantic 모델)로 검사한 값을 돌려준다. 실패는 예외가 아니라 LLMError.

    timeout_sec은 호출 한 번의 제한이라 재시도까지 합치면 최대 (1 + llm_transport_retries)배가 든다.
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
        timeout_sec = float(rules()["generate_timeout_sec"])
    json_schema = schema.model_json_schema()

    last = LLMError(kind="transport", message="호출하지 못했다")
    for attempt in range(1, 1 + 1 + int(rules()["llm_transport_retries"])):
        try:
            raw = client.complete(
                system, user, json_schema=json_schema, timeout_sec=timeout_sec, max_output_tokens=tokens
            )
        except LLMTransportError as e:
            last = LLMError(kind="transport", message=str(e), attempts=attempt)
            continue
        try:
            data = _parse_json(raw)
        except ValueError as e:
            return LLMError(kind="json", message=f"JSON이 아니다: {e}", raw=raw, attempts=attempt)
        try:
            return schema.model_validate(data)
        except ValidationError as e:
            return LLMError(kind="schema", message=_short(e), raw=raw, attempts=attempt)
    return last


def _short(e: ValidationError) -> str:
    parts = [f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()[:5]]
    return "스키마와 다르다 — " + "; ".join(parts)
