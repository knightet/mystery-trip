"""계약의 Error{code, message_ko, message_en, request_id} 응답. (B10에서 모든 엔드포인트로 넓힌다)"""

from __future__ import annotations

import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

log = logging.getLogger(__name__)

# code → (HTTP 상태, 한국어, 영어). 상태 코드는 contract_draft 2장 오류 표
MESSAGES: dict[str, tuple[int, str, str]] = {
    "VALIDATION_ERROR": (422, "요청 값이 올바르지 않아요. 입력을 확인해 주세요.",
                         "Some request values are invalid. Please check your input."),
    "NO_COURSE": (422, "조건에 맞는 코스를 찾지 못했어요. 날짜·시간·예산을 바꿔 다시 시도해 주세요.",
                  "We couldn't find a course for these conditions. Try another date, time or budget."),
    "GENERATION_TIMEOUT": (
        504,
        "코스를 만드는 데 {sec}초가 넘게 걸렸어요. 잠시 뒤 다시 시도해 주세요.",
        "Building your course took more than {sec} seconds. Please try again in a moment.",
    ),
    "INTERNAL_ERROR": (500, "서버에 문제가 생겼어요. 잠시 뒤 다시 시도해 주세요.",
                       "Something went wrong on the server. Please try again in a moment."),
}


class ApiError(Exception):
    def __init__(self, code: str, detail: str = "", **fmt):
        status, ko, en = MESSAGES[code]
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.status = code, status
        self.message_ko, self.message_en = ko.format(**fmt), en.format(**fmt)
        self.detail = detail  # 로그용 (응답에는 넣지 않는다)


def new_request_id() -> str:
    return "req_" + uuid.uuid4().hex[:12]


def error_response(err: ApiError) -> JSONResponse:
    rid = new_request_id()
    log.warning("%s %s %s", rid, err.code, err.detail)
    return JSONResponse(
        status_code=err.status,
        content={"code": err.code, "message_ko": err.message_ko, "message_en": err.message_en,
                 "request_id": rid},
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        return error_response(exc)

    @app.exception_handler(RequestValidationError)
    async def _bad_request(_: Request, exc: RequestValidationError):
        # 어느 칸이 틀렸는지만 로그에 (값은 남기지 않는다)
        where = ", ".join(".".join(str(p) for p in e.get("loc", ())) for e in exc.errors())
        return error_response(ApiError("VALIDATION_ERROR", where))
