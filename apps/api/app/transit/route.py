"""열린 단계 길 안내 (B9-2): 두 좌표 사이 경로를 카카오 길찾기로 찾는다.

- 직선거리가 rules.json route_walk_only_m 이하면 대중교통 대신 카카오 도보 경로를 부른다.
  도보 경로가 안 되면(키 없음·한도·오류) 직선거리로 추정한 도보 한 구간 (provider=ESTIMATE).
- 대중교통 경로의 앞뒤(출발점 → 첫 정류장, 마지막 정류장 → 장소)는 카카오가 선을 주지 않아
  도보 추정 구간으로 잇는다.
- 카카오 결과는 저장하지 않는다: DB(travel_cache 포함)에도, 메모리 캐시에도 두지 않는다
  (요청마다 새로 부른다).
- 하루 호출 수(KST 날짜 기준)를 API마다 세고 kakao_route_daily_cap을 넘기지 않는다.
  길 안내 한 번 = 카카오 1건.
  서버가 다시 켜지면 세던 수가 0이 된다 (Render 무료 서버는 잠들었다 깬다).
- 키가 없거나 한도·오류·결과 없음이면 예외 대신 available=False와 이유(reason)를 돌려준다.
- 로그에는 이유와 호출 수만 남긴다. 좌표·정류장 이름은 남기지 않는다.
이름 숨김은 여기서 하지 않는다. app/services/trips.py serialize_route 한 곳에서만 한다.
"""

from __future__ import annotations

import logging
import math
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from app import config
from app.clock import now_kst
from app.transit.kakao_local import KakaoLocalClient, LocalHit, pick_in, read_hits
from app.transit.kakao_route import (
    LINE_SEP,
    KakaoRouteClient,
    KakaoRouteError,
    KakaoRouteLimit,
    KakaoRouteNotFound,
    KakaoRouteTooClose,
    Point,
    RawLeg,
    RawRoute,
)

log = logging.getLogger(__name__)

KAKAO, ESTIMATE, NONE = "KAKAO", "ESTIMATE", "NONE"
TRANSIT, WALK, LOCAL = "publictraffic", "walk", "local"


@dataclass
class RouteResult:
    available: bool
    provider: str
    reason: str | None = None
    total_minutes: int | None = None
    fare: int | None = None
    legs: list[RawLeg] = field(default_factory=list)

    @classmethod
    def none(cls, reason: str) -> RouteResult:
        return cls(available=False, provider=NONE, reason=reason)

    @property
    def attribution(self) -> str | None:
        return None  # 카카오 길찾기는 따로 정한 출처 문구가 없다 (지도 위 카카오 로고는 앱이 가리지 않는다)


def straight_m(a: Point, b: Point) -> float:
    r = 6_371_000
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def walk_leg(a: Point, b: Point, rules: dict) -> RawLeg:
    """직선거리 × 보정값으로 추정한 도보 구간."""
    est = rules["estimate"]
    meters = straight_m(a, b) * est["detour_factor"]
    minutes = max(1, math.ceil(meters / est["walk_m_per_min"]))
    return RawLeg(mode="WALK", minutes=minutes, distance_m=int(round(meters)), path=[a, b], estimated=True)


def walk_estimate(a: Point, b: Point, rules: dict) -> RouteResult:
    leg = walk_leg(a, b, rules)
    return RouteResult(available=True, provider=ESTIMATE, total_minutes=leg.minutes, fare=0, legs=[leg])


def _limit_buses(legs: list[RawLeg], rules: dict) -> None:
    """같은 구간을 가는 버스 번호는 카카오가 준 순서대로 앞의 몇 개만 남긴다 (많으면 앱 카드가 찌그러진다)."""
    for leg in legs:
        if leg.mode == "BUS" and leg.line:
            leg.line = LINE_SEP.join(leg.line.split(LINE_SEP)[: rules["route_max_bus_names"]])


def _fill_paths(legs: list[RawLeg], origin: Point, dest: Point) -> None:
    """계약 path는 점 2개 이상. 카카오 대중교통 경로의 도보(WALKING) 구간은 선이 없을 때가 많다.
    선이 없으면 앞 구간의 끝 점 → 다음 구간의 첫 점으로 잇고 직선 표시(estimated)를 한다.
    (예전에는 출발점 → 도착점 전체로 이어 그려 지도에 엉뚱한 직선이 생겼다)"""
    for i, leg in enumerate(legs):
        if len(leg.path) == 1:
            leg.path = [leg.path[0], leg.path[0]]
        elif not leg.path:
            before = next((lg.path[-1] for lg in reversed(legs[:i]) if lg.path), origin)
            after = next((lg.path[0] for lg in legs[i + 1:] if lg.path), dest)
            leg.path = [before, after]
            leg.estimated = leg.mode == "WALK"


def _connect(raw: RawRoute, origin: Point, dest: Point, rules: dict) -> None:
    """구간 선이 이어지게 한다: 출발점 → 첫 점, 마지막 점 → 장소가 떨어져 있으면 도보 추정 구간을 붙인다."""
    legs = [lg for lg in raw.legs if lg.path]
    if not legs:
        return
    head, tail = legs[0].path[0], legs[-1].path[-1]
    if round(straight_m(origin, head)) > 0:
        if legs[0].mode == "WALK":
            legs[0].path.insert(0, origin)
        else:
            raw.legs.insert(0, walk_leg(origin, head, rules))
    if round(straight_m(tail, dest)) > 0:
        if legs[-1].mode == "WALK":
            legs[-1].path.append(dest)
        else:
            raw.legs.append(walk_leg(tail, dest, rules))


class RouteService:
    def __init__(self, client: KakaoRouteClient | None, rules: Callable[[], dict] = config.rules,
                 clock: Callable[[], datetime] = now_kst, local: KakaoLocalClient | None = None):
        self._client, self._rules, self._clock, self._local = client, rules, clock, local
        self._day: date | None = None
        self._calls: dict[str, int] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------ 하루 호출 수 (API마다)
    def calls_today(self, kind: str = TRANSIT) -> int:
        with self._lock:
            return self._calls.get(kind, 0) if self._day == self._clock().date() else 0

    def _take_call(self, kind: str, rules: dict) -> bool:
        """한 건 쓸 수 있으면 세고 True. 한도면 False."""
        with self._lock:
            today = self._clock().date()
            if self._day != today:
                self._day, self._calls = today, {}
            cap = rules["kakao_route_daily_cap"]
            used = self._calls.get(kind, 0)
            if used >= cap:
                return False
            self._calls[kind] = used + 1
            if used + 1 >= cap * rules["kakao_route_warn_ratio"]:
                log.warning("카카오 %s 오늘 %d/%d건", kind, used + 1, cap)
            return True

    # ------------------------------------------------------------ 출발·도착 위치 찾기
    def _ask_local(self, ask: Callable[[KakaoLocalClient], Any]) -> tuple[Any, str | None]:
        """카카오 로컬을 한 번 묻는다. (답, None) 또는 (None, 이유). 묻는 말·답은 저장·로그하지 않는다."""
        if self._local is None:
            return None, "NO_KEY"
        if not self._take_call(LOCAL, self._rules()):
            log.info("카카오 장소 검색 하루 한도 → 위치 없음")
            return None, "LIMIT"
        try:
            return ask(self._local), None
        except KakaoRouteLimit:
            log.warning("카카오 장소 검색 한도 (카카오 쪽)")
            return None, "LIMIT"
        except KakaoRouteError as e:
            log.warning("카카오 장소 검색 실패: %s", e)
            return None, "UPSTREAM_ERROR"

    def find_place(self, query: str, region: str = "대전") -> tuple[LocalHit | None, str | None]:
        """그 지역 안의 첫 결과. (찾은 곳, None) 또는 (None, 이유)."""
        docs, why = self._ask_local(lambda k: k.search(query))
        if why is not None:
            return None, why
        hit = pick_in(docs, region)
        return (hit, None) if hit else (None, "ORIGIN_NOT_FOUND")

    def search_places(self, query: str) -> tuple[list[LocalHit], str | None]:
        """지역을 가리지 않은 검색 결과 (사람이 고른다)."""
        docs, why = self._ask_local(lambda k: k.search(query))
        return ([], why) if why is not None else (read_hits(docs), None)

    def address_at(self, point: Point) -> tuple[str | None, str | None]:
        return self._ask_local(lambda k: k.address_at(point))

    def _real_walk(self, leg: RawLeg, rules: dict) -> None:
        """직선으로 그린 도보 구간(출발점 → 첫 정류장, 갈아타기, 마지막 정류장 → 장소)을
        카카오 도보 경로로 바꾼다.
        실제 길 모양·시간·거리가 된다. 키·한도·카카오 오류면 직선 추정 그대로 둔다 (저장 안 함)."""
        a, b = leg.path[0], leg.path[-1]
        if round(straight_m(a, b)) == 0 or self._client is None or not self._take_call(WALK, rules):
            return
        try:
            walk = self._client.walk(a, b).legs[0]
        except KakaoRouteError as e:
            log.info("도보 구간 카카오 경로 실패, 직선 추정 그대로: %s", type(e).__name__)
            return
        if len(walk.path) < 2:
            return
        path = list(walk.path)
        if path[0] != a:
            path.insert(0, a)  # 카카오 도보 선은 가까운 길에서 시작하니 정류장·장소 점과 잇는다
        if path[-1] != b:
            path.append(b)
        leg.path, leg.minutes, leg.distance_m, leg.estimated = path, walk.minutes, walk.distance_m, False

    # ------------------------------------------------------------ 찾기
    def find(self, origin: Point, dest: Point) -> RouteResult:
        # DB 좌표는 Decimal로 올 수 있다 (numeric 칸). 카카오 좌표(float)와 섞어 계산하니 float로 맞춘다
        origin, dest = (float(origin[0]), float(origin[1])), (float(dest[0]), float(dest[1]))
        rules = self._rules()
        if straight_m(origin, dest) <= rules["route_walk_only_m"]:
            return self._walk(origin, dest, rules)
        if self._client is None:
            return RouteResult.none("NO_KEY")
        if not self._take_call(TRANSIT, rules):
            log.info("카카오 대중교통 하루 한도 → 경로 없음")
            return RouteResult.none("LIMIT")
        try:
            raw = self._client.transit(origin, dest)
        except KakaoRouteTooClose:
            return self._walk(origin, dest, rules)
        except KakaoRouteNotFound:
            return RouteResult.none("NOT_FOUND")
        except KakaoRouteLimit:
            log.warning("카카오 대중교통 한도 (카카오 쪽)")
            return RouteResult.none("LIMIT")
        except KakaoRouteError as e:
            log.warning("카카오 대중교통 길찾기 실패: %s", e)
            return RouteResult.none("UPSTREAM_ERROR")
        return self._result(raw, origin, dest, rules)

    def _walk(self, origin: Point, dest: Point, rules: dict) -> RouteResult:
        """가까운 거리: 카카오 도보 경로. 안 되면 직선거리 추정 (가까우니 길 안내 없음보다 낫다)."""
        if self._client is None or not self._take_call(WALK, rules):
            return walk_estimate(origin, dest, rules)
        try:
            raw = self._client.walk(origin, dest)
        except KakaoRouteError as e:
            log.info("카카오 도보 경로 실패, 직선 추정으로: %s", type(e).__name__)
            return walk_estimate(origin, dest, rules)
        return self._result(raw, origin, dest, rules)

    def _result(self, raw: RawRoute, origin: Point, dest: Point, rules: dict) -> RouteResult:
        _limit_buses(raw.legs, rules)
        _fill_paths(raw.legs, origin, dest)
        _connect(raw, origin, dest, rules)
        for leg in raw.legs:
            if leg.mode == "WALK" and leg.estimated:
                self._real_walk(leg, rules)
        total = max(raw.total_minutes, sum(lg.minutes for lg in raw.legs))
        return RouteResult(available=True, provider=KAKAO, total_minutes=total, fare=raw.fare, legs=raw.legs)
