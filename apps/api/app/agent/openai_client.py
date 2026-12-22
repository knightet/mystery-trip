"""OpenAI 클라이언트 (LLMClient 구현). Responses API + Structured Outputs.

- 모델 이름은 LLM_MODEL, 키는 LLM_API_KEY에서만 받는다. 키는 로그·오류 문장에 넣지 않는다.
- json_schema는 strict 모드에 맞게 바꿔 보낸다(to_strict_schema). 최종 검사는 complete_json의 pydantic이 한다.
- timeout_sec은 요청을 보낸 때부터 답을 다 받을 때까지의 전체 시간이다. SDK 자체 재시도는 끈다(max_retries=0).
- 네트워크·시간 초과·제공자 오류, 답이 잘림, 거절은 모두 LLMTransportError.
"""

from __future__ import annotations

import base64
import copy
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Any

import openai

from app.agent.llm import LLMImage, LLMTransportError

DEFAULT_REASONING_EFFORT = "low"
SCHEMA_NAME = "response"

# strict 모드가 받지 않거나 결과에 영향이 없어 빼는 키워드. 값 검사는 pydantic이 다시 한다.
_DROP_KEYS = {
    "default",
    "title",
    "examples",
    "format",
    "uniqueItems",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "pattern",
    "discriminator",
}


def to_strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """pydantic JSON 스키마를 OpenAI strict 모드에 맞게 바꾼 복사본을 돌려준다.

    - 모든 object에 additionalProperties=false, properties 전부를 required에 넣는다.
    - default·minLength 같은 지원 밖 키워드는 뺀다. oneOf는 anyOf로, 단일 allOf는 펼친다.
    - dict[str, X] 같은 열린 object(additionalProperties가 스키마)는 strict에서 못 쓴다 → ValueError.
    """

    def walk(node: Any) -> Any:
        if isinstance(node, list):
            return [walk(x) for x in node]
        if not isinstance(node, dict):
            return node
        node = dict(node)
        # 키워드 이름과 같은 필드 이름(properties/$defs의 키)은 건드리지 않도록 아래에서 따로 처리한다.
        allof = node.get("allOf")
        if isinstance(allof, list) and len(allof) == 1 and isinstance(allof[0], dict):
            node.pop("allOf")
            node = {**allof[0], **node}
        if "oneOf" in node:
            node["anyOf"] = node.pop("oneOf")
        for key in _DROP_KEYS:
            node.pop(key, None)
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key in ("properties", "$defs", "definitions") and isinstance(value, dict):
                out[key] = {name: walk(sub) for name, sub in value.items()}
            else:
                out[key] = walk(value)
        if out.get("type") == "object" or "properties" in out:
            props = out.get("properties", {})
            extra = out.get("additionalProperties")
            if isinstance(extra, dict):
                raise ValueError("strict 모드는 dict[str, X] 같은 열린 object를 받지 않는다")
            out["properties"] = props
            out["required"] = list(props)
            out["additionalProperties"] = False
        return out

    return walk(copy.deepcopy(schema))


def _input_with_image(user: str, image: LLMImage) -> list[dict[str, Any]]:
    """사진은 base64 data URL로 보낸다 (파일 업로드 API는 쓰지 않는다). 이 값은 어디에도 기록하지 않는다."""
    url = f"data:{image.content_type};base64,{base64.b64encode(image.data).decode('ascii')}"
    return [
        {
            "role": "user",
            "content": [
                {"type": "input_text", "text": user},
                {"type": "input_image", "image_url": url},
            ],
        }
    ]


def _find_refusal(response: Any) -> bool:
    for item in getattr(response, "output", None) or []:
        if getattr(item, "type", None) != "message":
            continue
        for part in getattr(item, "content", None) or []:
            if getattr(part, "type", None) == "refusal":
                return True
    return False


def _provider_error(e: Exception) -> LLMTransportError:
    """오류 문장에는 종류·상태 코드만 쓴다 (제공자 메시지에 키 일부가 들어올 수 있다)."""
    if isinstance(e, openai.APITimeoutError):
        return LLMTransportError("OpenAI 요청 시간 초과")
    if isinstance(e, openai.APIConnectionError):
        return LLMTransportError("OpenAI에 연결하지 못했다")
    if isinstance(e, openai.APIStatusError):
        code = getattr(e, "code", None)
        extra = f", code={code}" if isinstance(code, str) else ""
        return LLMTransportError(f"OpenAI 제공자 오류 (HTTP {e.status_code}{extra})")
    return LLMTransportError(f"OpenAI 호출 실패 ({type(e).__name__})")


def _default_factory(api_key: str) -> Callable[[float], Any]:
    def make(timeout_sec: float) -> Any:
        return openai.OpenAI(api_key=api_key, max_retries=0, timeout=timeout_sec)

    return make


class OpenAIClient:
    """LLMClient 구현. 한 번 부르면 한 번만 요청한다(재시도는 complete_json)."""

    def __init__(
        self,
        model: str,
        api_key: str,
        *,
        reasoning_effort: str = DEFAULT_REASONING_EFFORT,
        sdk_factory: Callable[[float], Any] | None = None,
    ) -> None:
        self._model = model
        self._effort = reasoning_effort
        self._factory = sdk_factory or _default_factory(api_key)
        self.last_usage: dict[str, int] | None = None  # 마지막 호출의 토큰 수 (점검용)
        self.last_seconds: float | None = None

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
        try:
            strict = to_strict_schema(json_schema)
        except ValueError as e:
            raise LLMTransportError(f"스키마를 strict 모드로 바꿀 수 없다: {e}") from None

        kwargs: dict[str, Any] = {
            "model": self._model,
            "instructions": system,
            "input": user if image is None else _input_with_image(user, image),
            "reasoning": {"effort": self._effort},
            "text": {
                "format": {"type": "json_schema", "name": SCHEMA_NAME, "schema": strict, "strict": True}
            },
            "store": False,
            "timeout": timeout_sec,
        }
        if max_output_tokens is not None:
            kwargs["max_output_tokens"] = max_output_tokens

        started = time.monotonic()
        response = self._create_with_deadline(kwargs, timeout_sec)
        self.last_seconds = time.monotonic() - started
        self.last_usage = _usage(response)

        if _find_refusal(response):
            raise LLMTransportError("OpenAI 모델이 요청을 거절했다")
        status = getattr(response, "status", None)
        if status == "incomplete":
            details = getattr(response, "incomplete_details", None)
            reason = getattr(details, "reason", None) or "unknown"
            raise LLMTransportError(f"OpenAI 답이 잘렸다 ({reason})")
        if status not in (None, "completed"):
            raise LLMTransportError(f"OpenAI 답이 완료되지 않았다 (status={status})")
        text = getattr(response, "output_text", None)
        if not text:
            raise LLMTransportError("OpenAI 답에 글이 없다")
        return text

    def _create_with_deadline(self, kwargs: dict[str, Any], timeout_sec: float) -> Any:
        """요청부터 답을 다 받을 때까지 timeout_sec 안에 끝나지 않으면 연결을 닫고 실패시킨다."""
        sdk = self._factory(timeout_sec)
        pool = ThreadPoolExecutor(max_workers=1)
        future = pool.submit(sdk.responses.create, **kwargs)
        try:
            return future.result(timeout=timeout_sec)
        except FutureTimeout:
            raise LLMTransportError(f"OpenAI 답이 {timeout_sec:g}초 안에 오지 않았다") from None
        except openai.OpenAIError as e:
            raise _provider_error(e) from None
        except LLMTransportError:
            raise
        except Exception as e:  # SDK가 감싸지 않은 예외도 키가 섞이지 않게 종류만 남긴다
            raise LLMTransportError(f"OpenAI 호출 실패 ({type(e).__name__})") from None
        finally:
            pool.shutdown(wait=False)
            try:
                sdk.close()  # 시간 초과면 진행 중인 연결을 끊는다
            except Exception:  # noqa: BLE001
                pass


def _usage(response: Any) -> dict[str, int] | None:
    usage = getattr(response, "usage", None)
    if usage is None:
        return None
    out: dict[str, int] = {}
    for name in ("input_tokens", "output_tokens", "total_tokens"):
        value = getattr(usage, name, None)
        if isinstance(value, int):
            out[name] = value
    details = getattr(usage, "output_tokens_details", None)
    reasoning = getattr(details, "reasoning_tokens", None)
    if isinstance(reasoning, int):
        out["reasoning_tokens"] = reasoning
    return out
