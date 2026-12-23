"""타는 차 정하기: 출발 지역 → 코스 지역 → 돌아올 지역 (12/22 이태희 요청, 출발지를 대전 밖으로도).

- 바로 가는 차(direct_routes)가 있으면 그 차 한 번 (12/23. 서울 ↔ 대전도 여기에 있다),
- 없으면 대전 ↔ 지역 노선(transit_routes)으로: 한쪽이 대전이면 차 한 번, 아니면 대전에서 한 번 갈아탄다.
가는 길과 오는 길은 따로 정한다 (한쪽만 직행일 수 있다).
출발·도착이 모두 대전이면 예전과 같은 차가 나온다.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from app.repo.places import TransitRoute
from app.validator.pick import IN, OUT, pick_route

HUB = "대전"  # 직행이 없을 때 갈아타는 곳
HUB_TERMINAL = "대전역"  # 대전 안에서만 도는 코스가 떠나고 돌아가는 곳 (data/terminals.csv에 좌표가 있다)

START, END = "point:start", "point:end"  # 고른 출발·도착 위치. 좌표는 요청을 처리하는 동안만 들고 있다


@dataclass(frozen=True)
class Rides:
    """outbound는 코스 지역에 닿는 차, inbound는 코스 지역을 떠나는 차.
    갈아탈 때만 그 앞·뒤에 first(출발 지역 → 대전)·last(대전 → 돌아올 지역)가 있다."""

    first: TransitRoute | None = None
    outbound: TransitRoute | None = None
    inbound: TransitRoute | None = None
    last: TransitRoute | None = None
    complete: bool = True  # False = 필요한 노선이나 걸리는 시간이 표에 없다

    @property
    def going(self) -> list[TransitRoute]:
        return [r for r in (self.first, self.outbound) if r is not None]

    @property
    def returning(self) -> list[TransitRoute]:
        return [r for r in (self.inbound, self.last) if r is not None]


def base_terminal(routes_of: Callable[[str], list[TransitRoute]], region: str) -> str | None:
    """지역만 고른 사람이 떠나고 돌아가는 곳: 그 지역의 터미널·역. 교통편이 없으면 None."""
    if region == HUB:
        return HUB_TERMINAL
    routes = routes_of(region)
    back, go = pick_route(routes, IN), pick_route(routes, OUT)
    return back.from_terminal if back else go.to_terminal if go else None


def _no_direct(a: str, b: str) -> list[TransitRoute]:
    return []


def plan_rides(
    routes_of: Callable[[str], list[TransitRoute]],
    start: str,
    region: str,
    end: str,
    direct_of: Callable[[str, str], list[TransitRoute]] = _no_direct,
) -> Rides:
    """routes_of는 repo.transit_routes, direct_of는 repo.direct_routes."""
    if start == HUB and end == HUB:  # 예전과 똑같이 (걸리는 시간이 빈 노선도 그대로 검증 엔진이 추정)
        routes = routes_of(region)
        return Rides(outbound=pick_route(routes, OUT), inbound=pick_route(routes, IN))

    missing = False

    def leg(place: str, direction: str) -> TransitRoute:
        """대전 ↔ place. 걸리는 시간이 비어 있으면 반대 방향 값으로 (추정 표시)."""
        nonlocal missing
        routes = routes_of(place)
        route = pick_route(routes, direction)
        if route is not None and route.minutes is None:
            other = pick_route(routes, IN if direction == OUT else OUT)
            if other is not None and other.minutes is not None:
                route = replace(route, minutes=other.minutes, fare_is_estimate=True)
        if route is None or route.minutes is None:
            missing = True
        return route

    def between(a: str, b: str) -> list[TransitRoute]:
        if a == b:
            return []
        straight = pick_route(direct_of(a, b), OUT)
        if straight is not None:
            return [straight]
        if HUB in (a, b):
            return [leg(b, OUT) if a == HUB else leg(a, IN)]
        return [*between(a, HUB), *between(HUB, b)]

    going, returning = between(start, region), between(region, end)
    return Rides(
        first=going[0] if len(going) == 2 else None,
        outbound=going[-1] if going else None,
        inbound=returning[0] if returning else None,
        last=returning[1] if len(returning) == 2 else None,
        complete=not missing,
    )
