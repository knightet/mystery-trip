"""출발·도착 위치 찾기 (POST /base-places, 12/22): 장소 이름·주소 또는 휴대폰 위치 → 고를 수 있는 곳 목록.

곳마다 어느 지역인지(region)를 같이 준다. 우리가 다루지 않는 지역이면 null이고, 앱은 고를 수 없게 보여 준다.
검색어·좌표·결과는 저장하지 않고 로그에도 남기지 않는다 (app/transit/kakao_local.py).
"""

from __future__ import annotations

from app import config
from app.transit.kakao_local import region_of
from app.transit.route import RouteService

MOST = 8  # 화면에 보여 줄 만큼만


def _none(reason: str) -> dict:
    return {"reason": reason, "places": []}


def find_base_places(route: RouteService | None, query: str | None = None,
                     here: tuple[float, float] | None = None) -> dict:
    if route is None:
        return _none("NO_KEY")
    regions = config.enabled_regions()
    if here is not None:
        address, why = route.address_at(here)
        if address is None:
            return _none(why or "NOT_FOUND")
        return {"places": [{"name": address, "address": address, "region": region_of(address, regions),
                            "lat": here[0], "lng": here[1]}]}
    hits, why = route.search_places(query or "")
    if not hits:
        return _none(why or "NOT_FOUND")
    # 고를 수 있는 곳이 먼저. 같은 묶음 안에서는 카카오 순서 그대로
    rows = [{"name": h.name, "address": h.address, "region": region_of(h.address, regions),
             "lat": h.point[0], "lng": h.point[1]} for h in hits]
    return {"places": sorted(rows, key=lambda r: r["region"] is None)[:MOST]}
