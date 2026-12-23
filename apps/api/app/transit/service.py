"""get_travel(from_id, to_id, depart_at) -> TravelLeg (B6).

검증 엔진의 TravelFn과 도구 get_travel이 이걸 쓴다.

순서:
1. 같은 곳이면 0분.
2. 터미널 ↔ 터미널: transit_routes(seed)에서만 읽는다. API로 부르지 않는다.
   표에 없는 쌍은 대전 안에서 갈아타는 길이다: 두 터미널 좌표로 거리 추정.
3. demo_legs.json에 있는 구간이면 travel_cache → (없으면) TMAP. 하루 상한을 넘었거나 실패하면 거리 추정.
4. 버스가 드문 장소(data/local_bus.json)를 오가면 실제 버스 시각 (local_bus.py). 남은 차가 없으면 갈 수 없다.
5. 그 밖은 좌표 거리 추정. 터미널 좌표가 없으면 terminal_access_min 추정.
카카오 대중교통은 서버에서 부르지 않는다 (앱 화면에서 실시간).
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from agent_io import TravelLeg

from app.clock import KST, now_kst
from app.repo.places import TransitRoute
from app.transit.cache import TMAP, CachedLeg, TravelCache
from app.transit.estimate import CITY_BUS, WALK, Point, estimate_leg, same_place_leg, terminal_access_leg
from app.transit.local_bus import LocalBus, arrival
from app.transit.tmap import TmapClient, TmapError
from app.validator.engine import TravelUnavailable

log = logging.getLogger(__name__)

TERMINAL_PREFIX = "terminal:"


def is_terminal(key: str) -> bool:
    return key.startswith(TERMINAL_PREFIX)


def terminal_name(key: str) -> str:
    return key.removeprefix(TERMINAL_PREFIX)


def _start_of_day(now: datetime) -> datetime:
    d = now.astimezone(KST)
    return d.replace(hour=0, minute=0, second=0, microsecond=0)


@dataclass
class TravelService:
    points: dict[str, Point]
    rules: dict
    routes: list[TransitRoute] = field(default_factory=list)
    demo_legs: set[tuple[str, str]] = field(default_factory=set)
    local_buses: list[LocalBus] = field(default_factory=list)  # 버스가 드문 장소의 실제 시각
    tmap: TmapClient | None = None
    cache: TravelCache | None = None
    clock: Callable[[], datetime] = now_kst
    tmap_calls: int = 0  # 이 프로세스에서 실제로 부른 횟수 (테스트·로그용)
    _failed: dict[date, int] = field(default_factory=dict)  # 저장되지 않은 실패 호출도 한도에 센다

    def __call__(self, from_id: str, to_id: str, depart_at: datetime) -> TravelLeg:
        return self.get_travel(from_id, to_id, depart_at)

    def get_travel(self, from_id: str, to_id: str, depart_at: datetime) -> TravelLeg:
        if from_id == to_id:
            return same_place_leg(from_id, depart_at)
        if is_terminal(from_id) and is_terminal(to_id):
            return self._route_leg(from_id, to_id, depart_at)
        if (from_id, to_id) in self.demo_legs:
            leg = self._tmap_leg(from_id, to_id, depart_at)
            if leg is not None:
                return leg
        return self._estimate(from_id, to_id, depart_at)

    # ---------- 시외 (seed) ----------

    def _route_leg(self, from_id: str, to_id: str, depart_at: datetime) -> TravelLeg:
        a, b = terminal_name(from_id), terminal_name(to_id)
        route = next((r for r in self.routes if (r.from_terminal, r.to_terminal) == (a, b)), None)
        if route is None and from_id in self.points and to_id in self.points:
            return self._estimate(from_id, to_id, depart_at)  # 같은 도시 안에서 갈아타러 가는 길 (12/22)
        if route is None or route.minutes is None:
            raise TravelUnavailable(f"{a}→{b} 교통편 소요 시간이 교통편 표에 없다")
        return TravelLeg(
            from_id=from_id,
            to_id=to_id,
            mode=route.mode,
            minutes=route.minutes,
            distance_m=0,
            fare=route.fare or 0,
            depart_at=depart_at,
            arrive_at=depart_at + timedelta(minutes=route.minutes),
            provider="estimate",
            is_estimate=route.fare is None or route.fare_is_estimate,
        )

    # ---------- 거리 추정 ----------

    def _estimate(self, from_id: str, to_id: str, depart_at: datetime) -> TravelLeg:
        a, b = self.points.get(from_id), self.points.get(to_id)
        if a is not None and b is not None:
            leg = estimate_leg(from_id, to_id, a, b, depart_at, self.rules)
            buses = [x for x in self.local_buses if from_id in x.ride or to_id in x.ride]
            return leg if leg.mode == WALK or not buses else self._local_bus_leg(leg, buses)
        for key, pt in ((from_id, a), (to_id, b)):
            if pt is None and not is_terminal(key):
                raise TravelUnavailable(f"{key} 좌표가 없어 이동 시간을 구할 수 없다")
        return terminal_access_leg(from_id, to_id, depart_at, self.rules)

    def follows_timetable(self, from_id: str, to_id: str) -> bool:
        """떠나는 때마다 걸리는 시간이 다른 구간인지 (버스가 드문 장소). 검증의 '떠나야 할 시각'이 쓴다."""
        return any(from_id in x.ride or to_id in x.ride for x in self.local_buses)

    def _local_bus_leg(self, guess: TravelLeg, buses: list[LocalBus]) -> TravelLeg:
        """거리 추정 대신 실제 버스 시각으로. 시내에서 갈아타는 구간은 거리 추정을 쓴다."""

        def hop(a: str, b: str) -> tuple[int, int]:
            leg = estimate_leg(a, b, self.points[a], self.points[b], guess.depart_at, self.rules)
            return leg.minutes, leg.fare

        got = arrival(buses, guess.from_id, guess.to_id, guess.depart_at, hop)
        if got is None:
            raise TravelUnavailable(f"{guess.depart_at.astimezone(KST):%H:%M} 뒤에 다니는 버스가 없다")
        end, fare = got
        return guess.model_copy(update={
            "mode": CITY_BUS,
            "minutes": math.ceil((end - guess.depart_at).total_seconds() / 60),
            "arrive_at": end,
            "fare": fare,
        })

    # ---------- TMAP (데모 구간만) ----------

    def _calls_today(self, now: datetime) -> int:
        stored = self.cache.count_since(TMAP, _start_of_day(now)) if self.cache else 0
        return stored + self._failed.get(now.astimezone(KST).date(), 0)

    def _tmap_leg(self, from_id: str, to_id: str, depart_at: datetime) -> TravelLeg | None:
        now = self.clock()
        if self.cache is not None:
            hit = self.cache.get(from_id, to_id, now)
            if hit is not None:
                return self._from_cache(hit, depart_at)
        a, b = self.points.get(from_id), self.points.get(to_id)
        if self.tmap is None or self.cache is None or a is None or b is None:
            return None
        cap = self.rules["tmap_daily_cap"]
        used = self._calls_today(now)
        if used >= cap:
            log.info("TMAP 하루 상한 %s건 도달, 거리 추정 사용", cap)
            return None
        if used + 1 >= cap * self.rules["tmap_warn_ratio"]:
            log.warning(
                "TMAP 오늘 %s/%s건째 호출 (하루 한도의 %.0f%% 이상)", used + 1, cap, (used + 1) / cap * 100
            )
        self.tmap_calls += 1
        try:
            route = self.tmap.route(a, b, depart_at)
        except TmapError as e:
            day = now.astimezone(KST).date()
            self._failed[day] = self._failed.get(day, 0) + 1
            log.warning("TMAP 실패, 거리 추정 사용: %s", e)
            return None
        row = CachedLeg(
            provider=TMAP,
            from_key=from_id,
            to_key=to_id,
            mode=route.mode,
            minutes=route.minutes,
            fare=route.fare,
            distance_m=route.distance_m,
            fetched_at=now,
            expires_at=now + timedelta(hours=self.rules["tmap_cache_hours"]),
        )
        self.cache.put(row)
        return self._from_cache(row, depart_at)

    @staticmethod
    def _from_cache(c: CachedLeg, depart_at: datetime) -> TravelLeg:
        provider = "tmap" if c.provider == TMAP else "estimate"
        return TravelLeg(
            from_id=c.from_key,
            to_id=c.to_key,
            mode=c.mode,
            minutes=c.minutes,
            distance_m=c.distance_m or 0,
            fare=c.fare or 0,
            depart_at=depart_at,
            arrive_at=depart_at + timedelta(minutes=c.minutes),
            provider=provider,
            is_estimate=False,
        )
