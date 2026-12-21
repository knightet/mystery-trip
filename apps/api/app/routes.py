"""/api/v1 엔드포인트 (계약 packages/contracts/openapi.yaml)."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal
from uuid import UUID

from agent_io import GenerateRequest, RevealMode
from fastapi import APIRouter, Body, Depends, Path
from pydantic import BaseModel, ConfigDict, Field

from app.services.generate import GenerateDeps, generate

router = APIRouter(prefix="/api/v1")


@lru_cache
def _memory_store():
    from app.services.generate import MemoryGenerationStore

    return MemoryGenerationStore()


def get_generate_deps() -> GenerateDeps:
    """DATABASE_URL이 있으면 실제 DB, 없으면 개발용 가짜 장소 + 메모리 기록 (테스트에서 바꿔 끼운다)."""
    from app.db import database_url
    from app.repo.examples import FakeExampleRepo, PgExampleRepo
    from app.services.generate import PgGenerationStore, load_pipeline

    pipeline, name = load_pipeline()
    if database_url():
        return GenerateDeps(conn=None, examples=PgExampleRepo(), store=PgGenerationStore(),
                            pipeline=pipeline, pipeline_name=name)
    return GenerateDeps(conn=None, examples=FakeExampleRepo(), store=_memory_store(),
                        pipeline=pipeline, pipeline_name=name)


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


@lru_cache
def _memory_trips():
    from app.repo.trips import MemoryTripRepo

    return MemoryTripRepo(_memory_store())


def get_trip_deps():
    """DATABASE_URL이 있으면 실제 DB, 없으면 메모리 여행 + 개발용 가짜 장소 (테스트에서 바꿔 끼운다)."""
    from app.db import database_url
    from app.repo.places import get_place_repo
    from app.repo.trips import PgTripRepo
    from app.services.step_content import load_tags_fn
    from app.services.trips import TripDeps

    fn, _ = load_tags_fn()
    trips = PgTripRepo() if database_url() else _memory_trips()
    return TripDeps(trips=trips, places=get_place_repo(), tags_fn=fn)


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


@router.post("/trips/{code}/steps/{seq}/mission")
def submit_mission(code: str, seq: Seq, body: MissionBody, deps: TripDepsDep) -> dict:
    from app.services import trips

    return trips.submit_mission(deps, code, seq, str(body.mission_id), body.action, body.answer)


@router.post("/trips/{code}/advance")
def advance(code: str, deps: TripDepsDep) -> dict:
    from app.services import trips

    return trips.advance(deps, code)


@router.get("/trips/{code}/summary")
def summary(code: str, deps: TripDepsDep) -> dict:
    from app.services import trips

    return trips.summary(deps, code)
