"""/api/v1 엔드포인트 (계약 packages/contracts/openapi.yaml)."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID

from agent_io import ChatTurn, GenerateRequest, RevealMode
from fastapi import APIRouter, Body, Depends, Path, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app import config
from app.services.generate import GenerateDeps, generate

router = APIRouter(prefix="/api/v1")


@lru_cache
def _memory_store():
    from app.services.generate import MemoryGenerationStore

    return MemoryGenerationStore()


@lru_cache
def _content_ahead():
    """코스를 고르는 동안 미리 만든 태그·미션. /courses/generate가 넣고 /trips가 꺼낸다."""
    from app.services.ahead import ContentAhead

    return ContentAhead()


def get_generate_deps() -> GenerateDeps:
    """DATABASE_URL이 있으면 실제 DB, 없으면 개발용 가짜 장소 + 메모리 기록 (테스트에서 바꿔 끼운다)."""
    from app.db import database_url
    from app.repo.examples import FakeExampleRepo, PgExampleRepo
    from app.services.generate import PgGenerationStore, load_pipeline
    from app.services.step_content import load_tags_fn

    pipeline, name = load_pipeline()
    tags_fn, _ = load_tags_fn()
    if database_url():
        return GenerateDeps(conn=None, examples=PgExampleRepo(), store=PgGenerationStore(),
                            pipeline=pipeline, pipeline_name=name, tags_fn=tags_fn, ahead=_content_ahead())
    return GenerateDeps(conn=None, examples=FakeExampleRepo(), store=_memory_store(),
                        pipeline=pipeline, pipeline_name=name, tags_fn=tags_fn, ahead=_content_ahead())


@router.get("/health")
def health_v1() -> dict:
    return {"status": "ok"}


def get_regions_repo():
    """지역 목록용 장소 저장소. DB가 있으면 실제 DB, 없으면 개발용 가짜 장소 (테스트에서 바꿔 끼움)."""
    from app.repo.places import get_place_repo

    return get_place_repo()


@router.get("/regions")
def regions(repo: Annotated[object, Depends(get_regions_repo)]) -> dict:
    from app.services.regions import list_regions

    return list_regions(repo)


Deps = Annotated[GenerateDeps, Depends(get_generate_deps)]


@router.post("/courses/generate")
def generate_courses(request: GenerateRequest, deps: Deps) -> dict:
    # 동기 함수라 FastAPI가 스레드에서 돌린다 (DB·파이프라인이 이벤트 루프를 막지 않음)
    return generate(request, deps)


# ---------------------------------------------------------------- 여행 진행 (B9)
class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TripCreateBody(_Body):
    generation_id: UUID
    plan_index: int = Field(ge=0, le=2)
    reveal_mode: RevealMode


class ArriveBody(_Body):
    method: Literal["BUTTON", "GEO"] = "BUTTON"
    lat: float | None = None  # GEO일 때만. 저장하지 않음
    lng: float | None = None


class MissionBody(_Body):
    mission_id: UUID
    action: Literal["ANSWER", "DONE", "SKIP"]
    answer: str | None = None


class TripChatBody(_Body):
    """대화 (계약 TripChatRequest). AI에 보내고 버린다. 저장하지 않고 로그에도 남기지 않는다."""

    message: str = Field(min_length=1, max_length=config.rules()["chat_message_max_chars"], pattern=r"\S")
    history: list[ChatTurn] = Field(default=[], max_length=config.rules()["chat_history_max_turns"])
    lang: Literal["ko", "en"] | None = None  # 지금 화면 언어. 없으면 여행을 만들 때의 언어

    @field_validator("history")
    @classmethod
    def _short(cls, turns: list[ChatTurn]) -> list[ChatTurn]:
        if any(len(t.text) > config.rules()["chat_message_max_chars"] for t in turns):
            raise ValueError("history의 글이 너무 길다")
        return turns


@lru_cache
def _memory_trips():
    from app.repo.trips import MemoryTripRepo

    return MemoryTripRepo(_memory_store())


def get_trip_deps():
    """DATABASE_URL이 있으면 실제 DB, 없으면 메모리 여행 + 개발용 가짜 장소 (테스트에서 바꿔 끼운다)."""
    from app.db import database_url
    from app.repo.places import get_place_repo
    from app.repo.trips import PgTripRepo
    from app.services.photo import load_judge_fn
    from app.services.step_content import load_tags_fn
    from app.services.trip_change import load_chat_fn
    from app.services.trips import TripDeps

    fn, _ = load_tags_fn()
    trips = PgTripRepo() if database_url() else _memory_trips()
    return TripDeps(trips=trips, places=get_place_repo(), tags_fn=fn, photo_judge=load_judge_fn(),
                    route=_route_service(), terminal_points=_terminal_points(), ahead=_content_ahead(),
                    chat_fn=load_chat_fn())


@lru_cache
def _route_service():
    """B9-2 길 안내 (카카오 길찾기). KAKAO_REST_API_KEY가 없어도 만든다.
    키가 없으면 가까운 거리는 도보 추정, 나머지는 NO_KEY."""
    import os

    from app import config
    from app.transit.kakao_local import KakaoLocalClient
    from app.transit.kakao_route import KakaoRouteClient
    from app.transit.route import RouteService

    key = os.getenv("KAKAO_REST_API_KEY", "").strip()
    timeout = config.rules()["route_timeout_sec"]
    client = KakaoRouteClient(key, timeout) if key else None
    local = KakaoLocalClient(key, timeout) if key else None  # 대전 안 출발지 검색 (같은 REST 키)
    return RouteService(client, local=local)


@lru_cache
def _terminal_points():
    from app.transit import load_terminal_points

    return load_terminal_points()


TripDepsDep = Annotated[object, Depends(get_trip_deps)]
Seq = Annotated[int, Path(ge=1)]


@router.post("/trips")
def create_trip(body: TripCreateBody, deps: TripDepsDep) -> dict:
    from app.services import trips

    return trips.create_trip(deps, str(body.generation_id), body.plan_index, body.reveal_mode)


@router.get("/trips/{code}")
def get_trip(code: str, deps: TripDepsDep) -> dict:
    from app.services import trips

    return trips.get_trip(deps, code)


@router.post("/trips/{code}/steps/{seq}/arrive")
def arrive(code: str, seq: Seq, deps: TripDepsDep, body: Annotated[ArriveBody | None, Body()] = None) -> dict:
    from app.services import trips

    body = body or ArriveBody()  # 본문이 없으면 BUTTON (계약)
    return trips.arrive(deps, code, seq, body.method, body.lat, body.lng)


_MISSION_FIELDS = {"mission_id": {"type": "string", "format": "uuid"},
                   "action": {"type": "string", "enum": ["ANSWER", "DONE", "SKIP"]},
                   "answer": {"type": "string"}}
_MISSION_BODY = {  # /docs에 JSON·multipart 두 모양을 보이려고 (계약 submitMission과 같음)
    "required": True,
    "content": {
        "application/json": {"schema": {"type": "object", "required": ["mission_id", "action"],
                                        "properties": _MISSION_FIELDS}},
        "multipart/form-data": {"schema": {
            "type": "object", "required": ["mission_id", "action"],
            "properties": {**_MISSION_FIELDS, "photo": {
                "type": "string", "format": "binary", "description": "jpg·png, 5MB 이하. 판정 직후 버림"}}}},
    },
}


@router.post("/trips/{code}/steps/{seq}/mission", openapi_extra={"requestBody": _MISSION_BODY})
async def submit_mission(code: str, seq: Seq, request: Request, deps: TripDepsDep) -> dict:
    """JSON 또는 multipart(사진 선택, B9-1). 사진은 메모리에서만 쓴다 (app/services/photo.py)."""
    from app.services import trips
    from app.services.photo import read_multipart

    photo = None
    ctype = request.headers.get("content-type", "")
    if ctype.startswith("multipart/form-data"):
        data, photo = await read_multipart(request)
    elif ctype.startswith("application/x-www-form-urlencoded"):  # 사진 없는 폼 (건너뛰기 등)
        data = dict((await request.form()).items())
    else:
        try:
            data = await request.json()
        except ValueError as e:
            raise RequestValidationError([{"type": "json_invalid", "loc": ("body",), "msg": "JSON"}]) from e
    try:
        body = MissionBody.model_validate(data)
    except ValidationError as e:
        raise RequestValidationError(e.errors(include_url=False, include_input=False)) from e
    try:
        return await run_in_threadpool(trips.submit_mission, deps, code, seq, str(body.mission_id),
                                       body.action, body.answer, photo)
    finally:
        del photo  # 판정이 끝나면 바로 버린다


@router.get("/trips/{code}/steps/{seq}/route")
def step_route(code: str, seq: Seq, deps: TripDepsDep) -> dict:
    """열린 단계 길 안내 (B9-2). 사용자 위치는 받지 않는다."""
    from app.services import trips

    return trips.step_route(deps, code, seq)


class HereBody(BaseModel):
    """휴대폰 현재 위치 (계약 StepRouteRequest). 저장하지 않는다."""

    model_config = ConfigDict(extra="forbid")
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


@router.post("/trips/{code}/steps/{seq}/route")
def step_route_from_here(code: str, seq: Seq, body: HereBody, deps: TripDepsDep) -> dict:
    """현재 위치 → 열린 단계 길 안내 (12/22). 위치는 길을 찾는 데만 쓰고 버린다."""
    from app.services import trips

    return trips.step_route(deps, code, seq, here=(body.lat, body.lng))


class PlaceBody(BaseModel):
    """위치 하나: query 하나, 또는 lat·lng 둘 (계약 DepartureRouteRequest). 저장하지 않는다."""

    model_config = ConfigDict(extra="forbid")
    query: str | None = Field(default=None, min_length=1, max_length=60)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def _one_kind(self):
        coords = (self.lat is not None, self.lng is not None)
        if (self.query is not None) == any(coords) or coords[0] != coords[1]:
            raise ValueError("query 하나, 또는 lat·lng 둘 중 하나만")
        return self

    @property
    def point(self) -> tuple[float, float] | None:
        return (self.lat, self.lng) if self.query is None else None


@router.post("/base-places")
def base_places(body: PlaceBody, deps: TripDepsDep) -> dict:
    """출발·도착 위치 찾기 (12/22). 받은 글자·좌표와 결과는 저장하지 않는다."""
    from app.services.base_places import find_base_places

    return find_base_places(deps.route, query=body.query, here=body.point)


@router.post("/trips/{code}/departure-route")
def departure_route(code: str, body: PlaceBody, deps: TripDepsDep) -> dict:
    """출발지 → 첫 차 타는 곳(출발 지역 안 코스는 1번 장소) 길 안내 (12/22)."""
    from app.services import trips

    return trips.departure_route(deps, code, query=body.query, origin=body.point)


@router.post("/trips/{code}/return-route")
def return_route(code: str, body: PlaceBody, deps: TripDepsDep) -> dict:
    """돌아오는 차에서 내린 곳 → 고른 도착 위치 길 안내 (12/22)."""
    from app.services import trips

    return trips.return_route(deps, code, query=body.query, dest=body.point)


@router.post("/trips/{code}/advance")
def advance(code: str, deps: TripDepsDep) -> dict:
    from app.services import trips

    return trips.advance(deps, code)


@router.post("/trips/{code}/chat")
def chat(code: str, body: TripChatBody, deps: TripDepsDep) -> dict:
    """대화로 일정 바꾸기 (12/23): 말을 듣고 바꿀 안을 제안한다. 여행은 바뀌지 않는다."""
    from app.services import trip_change

    return trip_change.chat(deps, code, body.message, body.history, body.lang)


@router.post("/trips/{code}/changes/{change_id}/apply")
def apply_change(code: str, change_id: UUID, deps: TripDepsDep) -> dict:
    """제안대로 바꾼다. 지금 시각으로 한 번 더 검증한다."""
    from app.services import trip_change

    return trip_change.apply(deps, code, str(change_id))


@router.get("/trips/{code}/summary")
def summary(code: str, deps: TripDepsDep) -> dict:
    from app.services import trips

    return trips.summary(deps, code)
