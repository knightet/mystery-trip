"""사진 미션 제출 (B9-1, 12/20 안건 4 기본안 '넣음'): 사진 받기 → 판정 → 버리기.

- 사진은 메모리에서만 쓴다. 디스크·DB·로그·Storage에 남기지 않는다.
  multipart를 직접 메모리로 읽고(크기 상한), Starlette가 1MB를 넘는 파일을 임시 파일로 옮기지 않게 한다.
- 판정 함수는 임소영 님 app.agent.photo.judge_photo (A6-1).
  없으면 PHOTO_JUDGE_UNAVAILABLE(502)로 건너뛰기 안내.
  rules.json photo_judge_timeout_sec 안에 안 끝나거나 오류면 PHOTO_JUDGE_FAILED(502)로 건너뛰기 안내.
  AI가 애매하다고 하면 코드는 같고 문구만 '다시 찍어 주세요' (미션은 열린 채라 다시 보낼 수 있다).
- 받는 형식: jpg·png, 5MB 이하 (계약 openapi.yaml MissionMultipartRequest.photo 설명).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass

from fastapi import Request
from starlette.formparsers import MultiPartException, MultiPartParser

from app import config
from app.errors import ApiError

log = logging.getLogger(__name__)

PHOTO_MAX_MB = 5  # 계약 "jpg·png, 5MB 이하"
PHOTO_MAX_BYTES = PHOTO_MAX_MB * 1024 * 1024
FORM_OVERHEAD = 64 * 1024  # multipart 경계·글자 칸 몫
_MAGIC = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG\r\n\x1a\n": "image/png"}

# judge_photo(photo: bytes, content_type: str, question: str, lang: str) -> bool | {"passed": bool} | .passed
JudgeFn = Callable[[bytes, str, str, str], object]


@dataclass
class Photo:
    data: bytes
    content_type: str

    def __repr__(self) -> str:  # 로그·오류에 사진 바이트가 찍히지 않게
        return f"Photo({self.content_type}, {len(self.data)} bytes)"


def load_judge_fn() -> JudgeFn | None:
    try:
        from app.agent.photo import judge_photo  # A6-1 (임소영)
    except ImportError:
        return None
    return judge_photo


def sniff(data: bytes) -> str | None:
    return next((t for magic, t in _MAGIC.items() if data.startswith(magic)), None)


async def _read_capped(request: Request, limit: int) -> bytes:
    if int(request.headers.get("content-length") or 0) > limit:
        raise ApiError("PHOTO_TOO_LARGE", "content-length", mb=PHOTO_MAX_MB)
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > limit:
            raise ApiError("PHOTO_TOO_LARGE", "stream", mb=PHOTO_MAX_MB)
    return bytes(buf)


async def read_multipart(request: Request) -> tuple[dict[str, str], Photo | None]:
    """글자 칸과 사진(있으면). 사진은 메모리에만 있다."""
    body = await _read_capped(request, PHOTO_MAX_BYTES + FORM_OVERHEAD)

    async def once() -> AsyncIterator[bytes]:
        yield body

    parser = MultiPartParser(request.headers, once(), max_files=1, max_fields=10)
    parser.spool_max_size = len(body) + 1  # 이 크기까지는 임시 파일로 옮기지 않고 메모리에 둔다
    try:
        form = await parser.parse()
    except MultiPartException as e:
        raise ApiError("VALIDATION_ERROR", "multipart 형식 오류") from e
    try:
        fields = {k: v for k, v in form.multi_items() if isinstance(v, str)}
        upload = form.get("photo")
        if upload is None or isinstance(upload, str):
            return fields, None
        data = await upload.read()
    finally:
        await form.close()
    if len(data) > PHOTO_MAX_BYTES:
        raise ApiError("PHOTO_TOO_LARGE", f"{len(data)} bytes", mb=PHOTO_MAX_MB)
    kind = sniff(data)  # 앱이 보낸 content-type보다 파일 내용을 믿는다
    if kind is None:
        raise ApiError("PHOTO_UNSUPPORTED_TYPE", str(upload.content_type))
    return fields, (Photo(data, kind) if data else None)


def _passed(result: object) -> bool:
    if isinstance(result, bool):
        return result
    if isinstance(result, dict):
        return bool(result.get("passed"))
    return bool(result.passed)


def judge(fn: JudgeFn | None, photo: Photo, question: str, lang: str = "ko",
          timeout: float | None = None) -> bool:
    """통과면 True. 판정 함수가 없거나, 시간이 넘거나, 실패하면 건너뛰기 안내 오류."""
    if fn is None:
        raise ApiError("PHOTO_JUDGE_UNAVAILABLE", "app.agent.photo.judge_photo 없음")
    timeout = timeout if timeout is not None else config.rules()["photo_judge_timeout_sec"]
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        fut = pool.submit(fn, photo.data, photo.content_type, question, lang)
        result = fut.result(timeout=timeout)
        if getattr(result, "kind", None) == "unclear":  # LLMError. 어둡거나 흐린 사진 → 다시 찍기 안내
            raise ApiError("PHOTO_JUDGE_FAILED", "unclear", say="PHOTO_UNCLEAR")
        return _passed(result)
    except ApiError:
        raise
    except FutureTimeout as e:
        raise ApiError("PHOTO_JUDGE_FAILED", f"{timeout}초 넘음") from e
    except Exception as e:  # 오류 메시지에 사진 내용이 섞일 수 있어 종류만 남긴다
        raise ApiError("PHOTO_JUDGE_FAILED", type(e).__name__) from e
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
