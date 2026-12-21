"""/api/v1 엔드포인트 (계약 packages/contracts/openapi.yaml)."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from agent_io import GenerateRequest
from fastapi import APIRouter, Depends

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
