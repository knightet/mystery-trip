"""대전 안 출발 길 안내 계약: POST /trips/{code}/departure-route (12/22)."""

from tests.test_contracts import (  # noqa: F401
    CONFIG_DIR,
    EXAMPLES_DIR,
    component_validator,
    load_json,
    openapi,
    registry,
)


def test_request_is_query_or_coords(registry):  # noqa: F811
    v = component_validator(registry, "DepartureRouteRequest")
    assert v.is_valid({"query": "충남대학교"})
    assert v.is_valid({"lat": 36.37, "lng": 127.34})
    bad_bodies = ({}, {"query": ""}, {"query": "x" * 61}, {"lat": 36.37},
                  {"query": "a", "lat": 36.3, "lng": 127.3}, {"query": "a", "home": "b"})
    for bad in bad_bodies:
        assert not v.is_valid(bad), bad


def test_response_shape(registry):  # noqa: F811
    v = component_validator(registry, "DepartureRoute")
    ok = load_json(EXAMPLES_DIR / "departure_route.json")
    assert ok["available"] and ok["to_terminal"] and ok["leave_by"] < ok["arrive_by"]
    none = load_json(EXAMPLES_DIR / "departure_route_none.json")
    assert none["reason"] == "TOO_FAR" and none["legs"] == [] and none["leave_by"] is None
    city = {**none, "reason": "NO_KEY", "origin_name": None, "to_terminal": None, "arrive_by": None}
    assert v.is_valid(city)  # 대전 시내 코스: 1번 장소 이름 없음
    for leak in ("name", "alight_stop", "dest_name", "lat"):
        assert not v.is_valid({**ok, leak: "x"}), leak  # 장소 이름·좌표 키는 받지 않음
    assert not v.is_valid({**none, "reason": "NO_ORIGIN"})  # 출발지는 늘 받으므로 NO_ORIGIN은 없음


def test_departure_rules():
    rules = load_json(CONFIG_DIR / "rules.json")
    assert rules["departure_max_km"] > 0 and rules["departure_buffer_min"] >= 0
    assert "departure_max_km" in rules["_sources"] and "departure_buffer_min" in rules["_sources"]
