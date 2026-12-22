"""좌표 거리 추정 (B6 기본값). 직선거리 × detour_factor, walk_max_km까지 도보, 넘으면 시내버스.

시내버스 = 거리 ÷ 평균 속도 + 대기(transfer_buffer_min) + 정류장까지 걷기(bus_walk_min).
숫자는 모두 rules.json.
결과는 provider='estimate', is_estimate=True.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta

from agent_io import TravelLeg

EARTH_RADIUS_M = 6_371_000  # 지구 반지름 (상수, 규칙 숫자 아님)
WALK, CITY_BUS = "도보", "시내버스"

Point = tuple[float, float]  # (lat, lng)


def straight_m(a: Point, b: Point) -> float:
    """두 좌표 사이 직선거리(m), 하버사인."""
    (la1, lo1), (la2, lo2) = a, b
    p1, p2 = math.radians(la1), math.radians(la2)
    dp, dl = p2 - p1, math.radians(lo2 - lo1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(h))


def _leg(from_id, to_id, mode, minutes, distance_m, fare, depart_at: datetime) -> TravelLeg:
    return TravelLeg(
        from_id=from_id,
        to_id=to_id,
        mode=mode,
        minutes=minutes,
        distance_m=distance_m,
        fare=fare,
        depart_at=depart_at,
        arrive_at=depart_at + timedelta(minutes=minutes),
        provider="estimate",
        is_estimate=True,
    )


def estimate_leg(from_id: str, to_id: str, a: Point, b: Point, depart_at: datetime, rules: dict) -> TravelLeg:
    est = rules["estimate"]
    dist = straight_m(a, b) * est["detour_factor"]
    if dist <= est["walk_max_km"] * 1000:
        minutes = math.ceil(dist / est["walk_m_per_min"])
        return _leg(from_id, to_id, WALK, minutes, round(dist), 0, depart_at)
    ride = math.ceil(dist / 1000 / est["bus_km_per_h"] * 60)
    minutes = ride + rules["transfer_buffer_min"] + est["bus_walk_min"]
    return _leg(from_id, to_id, CITY_BUS, minutes, round(dist), est["city_bus_fare"], depart_at)


def terminal_access_leg(from_id: str, to_id: str, depart_at: datetime, rules: dict) -> TravelLeg:
    """터미널 좌표가 없을 때: 터미널↔장소를 시내버스 고정 추정(terminal_access_min)으로."""
    est = rules["estimate"]
    return _leg(from_id, to_id, CITY_BUS, est["terminal_access_min"], 0, est["city_bus_fare"], depart_at)


def same_place_leg(key: str, depart_at: datetime) -> TravelLeg:
    return _leg(key, key, WALK, 0, 0, 0, depart_at)
