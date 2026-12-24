"""출발·도착 위치 찾기 (POST /base-places, 12/22): 장소 이름·주소 또는 휴대폰 위치 → 고를 수 있는 곳 목록.

곳마다 어느 지역인지(region)를 같이 준다. 우리가 다루지 않는 지역이면 null이고,
대신 가까운 출발지(nearby)를 알려 준다 (12/24).
검색어·좌표·결과는 저장하지 않고 로그에도 남기지 않는다 (app/transit/kakao_local.py).
"""

from __future__ import annotations

from app import config
from app.transit.kakao_local import by_ship, region_of
from app.transit.loader import load_terminal_points
from app.transit.route import RouteService, straight_m
from app.validator.engine import terminal_key

MOST = 8  # 화면에 보여 줄 만큼만
NEARBY = 3  # 가까운 출발지. 가장 가까운 곳이 늘 가기 편한 곳은 아니라 몇 곳을 준다


def _none(reason: str) -> dict:
    return {"reason": reason, "places": []}


def _nearby(here: tuple[float, float], address: str) -> list[dict]:
    """목록에 없는 곳에서 가까운 출발지, 직선거리로 가까운 순서."""
    if by_ship(address):
        return []
    stations, points = config.start_stations(), load_terminal_points()
    spots = {r: points[terminal_key(t)] for r, t in stations.items() if terminal_key(t) in points}
    rows = [{"region": r, "terminal": stations[r], "km": round(straight_m(here, spots[r]) / 1000)}
            for r in config.start_regions() if r in spots]
    return sorted(rows, key=lambda r: r["km"])[:NEARBY]


def _place(name: str, address: str, point: tuple[float, float], regions: list[str]) -> dict:
    region = region_of(address, regions)
    row = {"name": name, "address": address, "region": region, "lat": point[0], "lng": point[1]}
    near = [] if region else _nearby(point, address)
    return row | ({"nearby": near} if near else {})


def find_base_places(route: RouteService | None, query: str | None = None,
                     here: tuple[float, float] | None = None) -> dict:
    if route is None:
        return _none("NO_KEY")
    regions = config.start_regions()
    if here is not None:
        address, why = route.address_at(here)
        if address is None:
            return _none(why or "NOT_FOUND")
        return {"places": [_place(address, address, here, regions)]}
    hits, why = route.search_places(query or "")
    if not hits:
        return _none(why or "NOT_FOUND")
    # 고를 수 있는 곳이 먼저. 같은 묶음 안에서는 카카오 순서 그대로
    rows = [_place(h.name, h.address, h.point, regions) for h in hits]
    return {"places": sorted(rows, key=lambda r: r["region"] is None)[:MOST]}
