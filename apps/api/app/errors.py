"""계약의 Error{code, message_ko, message_en, request_id} 응답과 요청 id 로그 (B10).

- 오류는 모두 이 모양으로 나간다: ApiError, 요청 모양 오류(422), 없는 주소(404), 안 되는 메서드(405),
  그 밖의 HTTP 오류, 처리하지 못한 예외(500).
- 요청마다 request_id를 만들어 응답 헤더 X-Request-Id와 오류 본문에 넣는다.
- 로그에는 request_id, 메서드, 경로 틀(/api/v1/trips/{code}), 상태, 걸린 시간, 오류 코드만 남긴다.
  위치(lat·lng), 키, 요청 본문, 쿼리, 여행 코드 원문은 남기지 않는다.
  uvicorn 접근 로그는 실제 경로(여행 코드 포함)를 찍어서 끈다.
"""

from __future__ import annotations

import logging
import re
import time
import traceback
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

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
    # ---- 여행 진행 (B9). 맨 아래 셋은 B9 제안 (계약 Error.code는 자유 문자열, 409·422 응답 안)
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
    "STEP_NOT_OPEN": (409, "길 안내는 아직 도착하지 않은 다음 장소만 볼 수 있어요.",  # B9-2 제안
                      "Directions are only for the next place you haven't reached yet."),
    "TRIP_FINISHED": (409, "이미 끝난 여행이에요.", "This trip has already finished."),
    "TOO_FAR": (409,
                "장소에서 {m}m 안으로 들어오면 열려요. 위치가 안 맞으면 '도착했어요' 버튼을 눌러 주세요.",
                "It opens within {m} m of the place. If your location is off, tap 'I'm here'."),
    # ---- 사진 미션 (B9-1). 413·502는 계약 PHOTO_TOO_LARGE·PHOTO_JUDGE_FAILED, 나머지 셋은 B9-1 제안
    "PHOTO_TOO_LARGE": (413, "사진이 너무 커요. {mb}MB 이하로 올려 주세요.",
                        "The photo is too large. Please upload one under {mb} MB."),
    "PHOTO_UNSUPPORTED_TYPE": (422, "jpg·png 사진만 올릴 수 있어요.",
                               "Only jpg or png photos can be uploaded."),
    # 미션 화면에는 '건너뛰기' 버튼이 없다. 안 해도 다음으로 갈 수 있다고 말한다
    "PHOTO_REQUIRED": (422, "사진을 골라 주세요. 미션은 건너뛰고 다음으로 가도 괜찮아요.",
                       "Please choose a photo. You can also move on without this mission."),
    "PHOTO_JUDGE_FAILED": (502, "사진을 확인하지 못했어요. 다시 보내 보거나 건너뛰고 다음으로 가도 괜찮아요.",
                           "We couldn't check the photo. Try sending it again, or just move on."),
    # 응답 코드로는 쓰지 않는다. PHOTO_JUDGE_FAILED 중 AI가 '애매함'이라고 답했을 때의 문구 (ApiError say)
    "PHOTO_UNCLEAR": (502, "사진만으로는 알아보기 어려워요. 더 밝고 가깝게 다시 찍어 주세요.",
                      "We can't quite tell from this photo. Please take a brighter, closer one."),
    "PHOTO_JUDGE_UNAVAILABLE": (502, "사진 확인을 준비하고 있어요. 미션은 건너뛰고 다음으로 가도 괜찮아요.",
                                "Photo checking isn't ready yet. You can move on without this mission."),
    # ---- 대화로 일정 바꾸기 (12/23)
    "CHAT_NOT_READY": (409, "첫 장소에 도착한 뒤부터 일정을 바꿀 수 있어요.",
                       "You can change the plan after you reach the first place."),
    "CHAT_LIMIT": (409, "이 여행에서 바꿀 수 있는 횟수를 다 썼어요. 지금 일정대로 즐겨 주세요.",
                   "You've used all the changes for this trip. Enjoy the plan as it is."),
    "CHAT_UNAVAILABLE": (502, "말을 알아듣지 못했어요. 잠시 뒤 다시 말해 주세요.",
                         "I couldn't get that. Please try again in a moment."),
    "CHANGE_GONE": (409, "그사이 상황이 달라져서 바꾸지 않았어요. 다시 말해 주세요.",
                    "Things changed in the meantime, so the plan stays as it was. Please ask again."),
    # ---- B10: 주소·메서드가 틀린 요청 (FastAPI 기본 {"detail": ...} 대신)
    "BAD_REQUEST": (400, "요청을 처리할 수 없어요. 앱을 최신으로 바꿔 다시 시도해 주세요.",
                    "We couldn't process this request. Please update the app and try again."),
    "NOT_FOUND": (404, "없는 주소예요. 앱을 최신으로 바꿔 다시 시도해 주세요.",
                  "This address doesn't exist. Please update the app and try again."),
    "METHOD_NOT_ALLOWED": (405, "이 주소에서는 쓸 수 없는 요청 방식이에요.",
                           "This request method isn't allowed for this address."),
    "INTERNAL_ERROR": (500, "서버에 문제가 생겼어요. 잠시 뒤 다시 시도해 주세요.",
                       "Something went wrong on the server. Please try again in a moment."),
}


class ApiError(Exception):
    def __init__(self, code: str, detail: str = "", *, status: int | None = None,
                 say: str | None = None, **fmt):
        """say: 코드는 그대로 두고 문구만 MESSAGES의 다른 것을 쓸 때."""
        default_status, ko, en = MESSAGES[code]
        if say is not None:
            _, ko, en = MESSAGES[say]
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.status = code, status or default_status
        self.message_ko, self.message_en = ko.format(**fmt), en.format(**fmt)
        self.detail = detail  # 로그용 (응답에는 넣지 않는다). 위치·키·여행 코드 원문을 넣지 않는다


REQUEST_ID_HEADER = "X-Request-Id"
_CLIENT_ID = re.compile(r"[A-Za-z0-9_.-]{6,64}")  # 앱이 보낸 id는 이 모양일 때만 이어 쓴다
_HTTP_CODES = {400: "BAD_REQUEST", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}


def new_request_id() -> str:
    return "req_" + uuid.uuid4().hex[:12]


def request_id_of(request: Request) -> str:
    rid = getattr(request.state, "request_id", None)
    if rid is None:  # 미들웨어를 거치지 않은 경우
        rid = request.state.request_id = new_request_id()
    return rid


def error_response(err: ApiError, request: Request) -> JSONResponse:
    rid = request_id_of(request)
    log.warning("%s %s %s %s", rid, err.status, err.code, err.detail)
    return JSONResponse(
        status_code=err.status,
        content={"code": err.code, "message_ko": err.message_ko, "message_en": err.message_en,
                 "request_id": rid},
        headers={REQUEST_ID_HEADER: rid},
    )


def route_template(request: Request) -> str:
    """실제 경로 대신 경로 틀. 맞는 주소가 없으면 '-' (들어온 경로 문자열은 로그에 남기지 않는다)."""
    return getattr(request.scope.get("route"), "path", None) or "-"


def _where(exc: BaseException) -> str:
    """처리 못 한 예외는 종류와 마지막 위치만 (메시지에는 DB 값·요청 값이 섞일 수 있다)."""
    frames = traceback.extract_tb(exc.__traceback__)
    if not frames:
        return type(exc).__name__
    last = frames[-1]
    path = last.filename.replace("\\", "/").rsplit("/apps/api/", 1)[-1]
    return f"{type(exc).__name__} at {path}:{last.lineno}"


def install_error_handlers(app: FastAPI) -> None:
    # uvicorn 접근 로그는 실제 경로(여행 코드)를 찍는다 → 끄고 아래 미들웨어가 경로 틀로 남긴다.
    # uvicorn은 앱을 불러오기 전에 로그 설정을 하므로 여기서 꺼도 유지된다.
    logging.getLogger("uvicorn.access").disabled = True

    @app.middleware("http")
    async def _request_id(request: Request, call_next):
        sent = request.headers.get(REQUEST_ID_HEADER, "")
        rid = request.state.request_id = sent if _CLIENT_ID.fullmatch(sent) else new_request_id()
        t0 = time.monotonic()
        try:
            response = await call_next(request)
        except Exception as e:  # 어떤 예외든 계약 모양 500으로 (메시지는 로그에도 남기지 않는다)
            log.error("%s 500 INTERNAL_ERROR %s", rid, _where(e))
            response = error_response(ApiError("INTERNAL_ERROR"), request)
        response.headers[REQUEST_ID_HEADER] = rid
        log.info("%s %s %s %s %dms", rid, request.method, route_template(request), response.status_code,
                 (time.monotonic() - t0) * 1000)
        return response

    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError):
        return error_response(exc, request)

    @app.exception_handler(RequestValidationError)
    async def _bad_request(request: Request, exc: RequestValidationError):
        # 어느 칸이 틀렸는지만 로그에 (값은 남기지 않는다)
        where = ", ".join(".".join(str(p) for p in e.get("loc", ())) for e in exc.errors())
        return error_response(ApiError("VALIDATION_ERROR", where), request)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        code = _HTTP_CODES.get(exc.status_code)
        if code is None:
            code = "INTERNAL_ERROR" if exc.status_code >= 500 else "BAD_REQUEST"
        response = error_response(ApiError(code, f"http {exc.status_code}", status=exc.status_code), request)
        for k, v in (exc.headers or {}).items():  # 405의 Allow 헤더 등
            response.headers.setdefault(k, v)
        return response
