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
    # ---- 여행 진행 (B9). 맨 아래 넷은 B9 제안 (계약 Error.code는 자유 문자열, 409·422 응답 안)
    "GENERATION_NOT_FOUND": (404, "고른 코스를 찾지 못했어요. 코스를 다시 만들어 주세요.",
                             "We couldn't find that course. Please generate courses again."),
    "TRIP_NOT_FOUND": (404, "여행을 찾지 못했어요. 공유 코드를 확인해 주세요.",
                       "We couldn't find that trip. Please check the share code."),
    "STEP_NOT_FOUND": (404, "그런 단계가 없어요.", "That step doesn't exist."),
    "MISSION_NOT_FOUND": (404, "그런 미션이 없어요.", "That mission doesn't exist."),
    "REVEAL_MODE_MISMATCH": (422, "코스를 만들 때 고른 공개 방식과 달라요.",
                             "The reveal mode differs from the one used to generate the courses."),
    "STEP_LOCKED": (409, "아직 열리지 않은 단계예요. 도착부터 해 주세요.",
                    "This step isn't open yet. Please arrive first."),
    "SUMMARY_NOT_READY": (409, "여행을 다 마치거나 귀가 시각이 지나야 전체 코스를 볼 수 있어요.",
                          "The full course opens after you finish or once it's time to head home."),
    "STEP_ALREADY_DONE": (409, "이미 끝낸 단계예요.", "This step is already finished."),
    "TRIP_FINISHED": (409, "이미 끝난 여행이에요.", "This trip has already finished."),
    "TOO_FAR": (409,
                "장소에서 {m}m 안으로 들어오면 열려요. 위치가 안 맞으면 '도착했어요' 버튼을 눌러 주세요.",
                "It opens within {m} m of the place. If your location is off, tap 'I'm here'."),
    "PHOTO_MISSION_SKIP_ONLY": (422, "사진 제출은 아직 준비 중이에요. 이번에는 건너뛰기를 눌러 주세요.",
                                "Photo upload isn't ready yet. Please skip this mission for now."),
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
