"""도구 묶음 build_tools(conn, request) — 소영 님 파이프라인(A)과 eval(A7·A8)이 import해서 쓴다.

    from app.services.tools import build_tools
    tools = build_tools(conn, request)          # conn: psycopg 연결, PlaceRepo, 또는 None(.env의 DB)
    result = generate_courses(request, tools)   # agent_io.AgentTools 모양

- list_candidates(request) → list[Candidate]: 고른 지역 1곳, 그날 여는 검증완료 장소만
- get_travel(from_id, to_id, depart_at) → TravelLeg: B6 (거리 추정 기본, 데모 구간만 TMAP)
- validate_plan(plan) → ValidationResult: B5. 날짜·예산·인원·return_by는 여기서 request로 묶는다
DB는 만들 때 한 번만 읽고(장소·공휴일·교통편) 그 뒤로는 메모리에서 쓴다.
"""

from __future__ import annotations

import logging
import threading
import time
from contextlib import nullcontext
from dataclasses import dataclass, replace
from datetime import datetime

from agent_io import Candidate, GenerateRequest, PlanDraft, TravelLeg, ValidationResult

from app import config
from app.candidates import CandidateResult, choose_region, list_candidates
from app.repo.places import FakePlaceRepo, PgPlaceRepo, PlaceRepo, get_place_repo
from app.validator import ValidationData, load_validation_data, validate
from app.validator.engine import TravelFn
from app.validator.rides import END, START

log = logging.getLogger(__name__)


@dataclass
class CourseTools:
    """agent_io.AgentTools 구현. 한 요청(지역 1곳)에 하나."""

    request: GenerateRequest
    region: str
    repo: PlaceRepo  # 메모리에 읽어 둔 장소 (FakePlaceRepo)
    candidates: CandidateResult
    travel: TravelFn
    data: ValidationData

    def list_candidates(self, request: GenerateRequest) -> list[Candidate]:
        if request == self.request:
            return list(self.candidates.candidates)
        return list_candidates(request, self.repo, region=self.region).candidates

    def get_travel(self, from_id: str, to_id: str, depart_at: datetime) -> TravelLeg:
        """좌표가 없는 장소면 app.validator.TravelUnavailable을 던진다."""
        return self.travel(from_id, to_id, depart_at)

    def validate_plan(self, plan: PlanDraft) -> ValidationResult:
        return validate(plan, self.data)


def _as_repo(conn) -> PlaceRepo:
    if conn is None:
        return get_place_repo()
    if hasattr(conn, "places"):  # 이미 PlaceRepo (FakePlaceRepo 등)
        return conn
    # psycopg 연결: 빌려 쓰고 닫지 않는다 (with conn이 닫아 버리지 않게)
    return PgPlaceRepo(connect=lambda: nullcontext(conn))


def snapshot(repo: PlaceRepo) -> FakePlaceRepo:
    """장소·공휴일·교통편을 한 번에 읽어 메모리 저장소로 (요청 한 번에 DB 4번)."""
    return FakePlaceRepo(repo.places(verified_only=False), repo.holidays(), repo.transit_routes(),
                         repo.direct_routes())


class SnapshotCache:
    """장소·교통편을 메모리에 잠깐 둔다. 코스를 만들 때마다 DB를 읽느라 1~2초가 걸렸다 (12/23).

    places_fresh_sec 안이면 그대로 쓰고, places_keep_sec 안이면 있는 것으로 답하면서 뒤에서 새로 읽는다.
    그보다 오래됐거나 처음이면 읽고 나서 답한다. 여행 진행(도착·미션)은 이것을 쓰지 않고 DB를 바로 본다."""

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()  # 여러 요청이 동시에 와도 DB는 한 번만 읽는다
        self._snap: FakePlaceRepo | None = None
        self._read_at = 0.0
        self._refreshing = False

    def get(self, repo: PlaceRepo) -> FakePlaceRepo:
        rules = config.rules()
        with self._lock:
            age = self._clock() - self._read_at
            if self._snap is None or age > rules["places_keep_sec"]:
                self._store(snapshot(repo))
            elif age > rules["places_fresh_sec"] and not self._refreshing:
                self._refreshing = True
                threading.Thread(target=self._refresh, args=(repo,), daemon=True).start()
            return self._snap

    def _store(self, snap: FakePlaceRepo) -> None:
        self._snap, self._read_at = snap, self._clock()

    def _refresh(self, repo: PlaceRepo) -> None:
        try:
            snap = snapshot(repo)
            with self._lock:
                self._store(snap)
        except Exception:  # 다음 요청이 다시 해 본다. 그동안은 있는 것을 쓴다
            log.exception("장소를 새로 읽지 못했습니다")
        finally:
            self._refreshing = False


_cache = SnapshotCache()


def current_snapshot(conn) -> FakePlaceRepo:
    """코스 만들기용. 실제 DB면 메모리에 둔 것을 쓰고, 연결이나 저장소를 직접 주면(테스트 등) 바로 읽는다."""
    repo = _as_repo(conn)
    return _cache.get(repo) if conn is None and isinstance(repo, PgPlaceRepo) else snapshot(repo)


def _with_points(travel: TravelFn, request: GenerateRequest) -> TravelFn:
    """고른 출발·도착 위치의 좌표를 이동 시간 계산에 더한다. 이 요청의 도구 안에만 있고 저장하지 않는다."""
    from app.transit.service import TravelService

    chosen = {k: (p.lat, p.lng) for k, p in ((START, request.start_point), (END, request.end_point)) if p}
    if not chosen or not isinstance(travel, TravelService):
        return travel
    return replace(travel, points={**travel.points, **chosen})


def build_tools(conn, request: GenerateRequest, *, region: str | None = None,
                travel: TravelFn | None = None) -> CourseTools:
    """region이 없으면 decisions.md '지역 고르기' 기본안 (DEMO_REGION → 켜진 지역 중 seed).
    travel이 없으면 B6 build_travel_service (TMAP_APP_KEY가 있으면 데모 구간만 TMAP)."""
    snap = snapshot(_as_repo(conn))
    region = region or choose_region(snap, request.seed, config.rules())
    cands = list_candidates(request, snap, region=region)
    if travel is None:
        from app.transit import build_travel_service

        travel = build_travel_service(snap)
    travel = _with_points(travel, request)
    data = load_validation_data(snap, request, region, travel,
                                candidate_ids={c.place_id for c in cands.candidates})
    return CourseTools(request=request, region=region, repo=snap, candidates=cands, travel=travel, data=data)
