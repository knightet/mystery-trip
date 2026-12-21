"""열린 단계 길 안내 (B9-2): 두 좌표 사이 대중교통 경로를 ODsay로 찾는다.

- 직선거리가 rules.json route_walk_only_m 이하면 ODsay를 부르지 않고 도보 추정 한 구간
  (ODsay 오류 -98과 같은 기준).
- ODsay 결과는 이 프로세스 메모리에만 route_cache_min 분 둔다. DB(travel_cache 포함)에는 넣지 않는다.
- 하루 호출 수(KST 날짜 기준)를 세고 odsay_daily_cap을 넘기지 않는다. 길 안내 한 번 = 길찾기 1 + 경로선 1.
  서버가 다시 켜지면 세던 수가 0이 된다 (Render 무료 서버는 잠들었다 깬다) — 한도가 빡빡하면 cap을 낮춘다.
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
from datetime import date, datetime, timedelta

from app import config
from app.clock import now_kst
from app.transit.odsay import (
    OdsayClient,
    OdsayError,
    OdsayNotFound,
    OdsayTooClose,
    Point,
    RawLeg,
    RawRoute,
    apply_lanes,
)

log = logging.getLogger(__name__)

ODSAY, ESTIMATE, NONE = "ODSAY", "ESTIMATE", "NONE"
ATTRIBUTION = "powered by www.ODsay.com"  # ODsay 상표사용가이드 텍스트형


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
        return ATTRIBUTION if self.provider == ODSAY else None


def straight_m(a: Point, b: Point) -> float:
    r = 6_371_000
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def walk_estimate(a: Point, b: Point, rules: dict) -> RouteResult:
    est = rules["estimate"]
    meters = straight_m(a, b) * est["detour_factor"]
    minutes = max(1, math.ceil(meters / est["walk_m_per_min"]))
    leg = RawLeg(mode="WALK", minutes=minutes, distance_m=int(round(meters)), path=[a, b])
    return RouteResult(available=True, provider=ESTIMATE, total_minutes=minutes, fare=0, legs=[leg])


def _key(a: Point, b: Point) -> tuple:
    return tuple(round(v, 5) for v in (*a, *b))


class RouteService:
    def __init__(self, client: OdsayClient | None, rules: Callable[[], dict] = config.rules,
                 clock: Callable[[], datetime] = now_kst):
        self._client, self._rules, self._clock = client, rules, clock
        self._cache: dict[tuple, tuple[datetime, RouteResult]] = {}
        self._day: date | None = None
        self._calls = 0
        self._lock = threading.Lock()

    # ------------------------------------------------------------ 하루 호출 수
    def calls_today(self) -> int:
        with self._lock:
            return self._calls if self._day == self._clock().date() else 0

    def _take_call(self, rules: dict) -> bool:
        """한 건 쓸 수 있으면 세고 True. 한도면 False."""
        with self._lock:
            today = self._clock().date()
            if self._day != today:
                self._day, self._calls = today, 0
            cap = rules["odsay_daily_cap"]
            if self._calls >= cap:
                return False
            self._calls += 1
            if self._calls >= cap * rules["odsay_warn_ratio"]:
                log.warning("ODsay 오늘 %d/%d건", self._calls, cap)
            return True

    # ------------------------------------------------------------ 찾기
    def find(self, origin: Point, dest: Point) -> RouteResult:
        rules = self._rules()
        if straight_m(origin, dest) <= rules["route_walk_only_m"]:
            return walk_estimate(origin, dest, rules)
        if self._client is None:
            return RouteResult.none("NO_KEY")
        key, now = _key(origin, dest), self._clock()
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] > now:
                return hit[1]
            self._cache = {k: v for k, v in self._cache.items() if v[0] > now}  # 지난 것은 버린다
        if not self._take_call(rules):
            log.info("ODsay 하루 한도 → 경로 없음")
            return RouteResult.none("LIMIT")
        try:
            raw = self._client.search_path(origin, dest)
        except OdsayTooClose:
            return walk_estimate(origin, dest, rules)
        except OdsayNotFound:
            result = RouteResult.none("NOT_FOUND")
            self._put(key, result, now, rules)
            return result
        except OdsayError as e:
            log.warning("ODsay 길찾기 실패: %s", type(e).__name__)
            return RouteResult.none("UPSTREAM_ERROR")
        self._shape(raw, rules)
        result = RouteResult(available=True, provider=ODSAY, total_minutes=raw.total_minutes, fare=raw.fare,
                             legs=raw.legs)
        self._put(key, result, now, rules)
        return result

    def _shape(self, raw: RawRoute, rules: dict) -> None:
        """경로선(loadLane). 실패하거나 한도면 정류장 좌표를 이은 선 그대로."""
        if not raw.map_obj or not any(lg.mode != "WALK" for lg in raw.legs) or not self._take_call(rules):
            return
        try:
            apply_lanes(raw, self._client.load_lane(raw.map_obj))
        except OdsayError as e:
            log.info("ODsay 경로선 실패, 정류장 좌표로: %s", type(e).__name__)

    def _put(self, key: tuple, result: RouteResult, now: datetime, rules: dict) -> None:
        with self._lock:
            self._cache[key] = (now + timedelta(minutes=rules["route_cache_min"]), result)
