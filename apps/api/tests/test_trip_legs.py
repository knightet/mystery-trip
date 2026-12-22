"""B9-4 첫 장소 안내: 여행 응답에 대전 → 지역 첫 구간(outbound_bus)과 귀가 구간(return_bus)."""

from datetime import timedelta

from agent_io import ValidationResult

from app.repo.places import TransitRoute
from app.services.cards import intercity_legs
from tests.test_contracts import openapi, registry  # noqa: F401
from tests.test_trips import client, repo, start, valid  # noqa: F401

OUT = TransitRoute(region="대전", direction="가는 편", mode="시외버스", from_terminal="대전복합터미널",
                   to_terminal="공주종합버스터미널", minutes=60, fare=6100, fare_is_estimate=False,
                   first_departure=None, last_departure=None, last_departure_next_day=False)
IN = TransitRoute(region="대전", direction="오는 편", mode="시외버스", from_terminal="공주종합버스터미널",
                  to_terminal="대전복합터미널", minutes=60, fare=6100, fare_is_estimate=False,
                  first_departure=None, last_departure=None, last_departure_next_day=False)


def with_terminals(check: dict) -> dict:
    """검증 타임라인 앞뒤에 시외 구간(터미널 → 터미널)을 붙인다. 실제 지역 코스의 모양."""
    tl = check["timeline"]
    parsed = ValidationResult.model_validate(check).timeline
    first, last = parsed[0], parsed[-1]
    go = {**tl[0], "kind": "MOVE", "from_id": "terminal:대전복합터미널",
          "to_id": "terminal:공주종합버스터미널",
          "mode": "시외버스", "place_id": None,
          "start_at": (first.start_at - timedelta(minutes=70)).isoformat(),
          "end_at": (first.start_at - timedelta(minutes=10)).isoformat()}
    back = {**tl[-1], "kind": "MOVE", "from_id": "terminal:공주종합버스터미널",
            "to_id": "terminal:대전복합터미널",
            "mode": "시외버스", "place_id": None,
            "start_at": (last.end_at + timedelta(minutes=20)).isoformat(),
            "end_at": (last.end_at + timedelta(minutes=80)).isoformat()}
    return {**check, "timeline": [go, *tl, back]}


def test_city_trip_has_null_legs(client, registry):  # noqa: F811
    """대전 시내 코스: 시외 구간이 없어 둘 다 null (키는 있음)."""
    data = start(client)
    valid(registry, "TripCreateResponse", data)
    trip = data["trip"]
    assert trip["outbound_bus"] is None and trip["return_bus"] is None
    assert client.get(f"/api/v1/trips/{data['share_code']}").json() == trip


def test_region_trip_shows_first_leg_and_way_home(client, registry, monkeypatch):  # noqa: F811
    data = start(client)
    code = data["share_code"]
    record = client.trips.trips.load(code)
    gen = client.trips.trips.generation(record.generation_id)
    gen["checks"] = [with_terminals(c) for c in gen["checks"]]
    monkeypatch.setattr(client.trips.places, "transit_routes", lambda region: [OUT, IN])

    trip = client.get(f"/api/v1/trips/{code}").json()
    valid(registry, "TripPublic", trip)
    out, back = trip["outbound_bus"], trip["return_bus"]
    assert (out["from_terminal"], out["to_terminal"], out["mode"], out["fare"]) == (
        "대전복합터미널", "공주종합버스터미널", "시외버스", 6100)
    assert out["depart_at"].endswith("+09:00") and out["depart_at"] < out["arrive_at"]
    assert (back["from_terminal"], back["to_terminal"]) == ("공주종합버스터미널", "대전복합터미널")
    assert out["arrive_at"] < trip["steps"][0]["planned_arrive_at"] < back["depart_at"]

    # 코스 카드와 같은 값 (카드의 outbound_bus·return_time과 한 함수)
    check = ValidationResult.model_validate(gen["checks"][record.plan_index])
    card_out, card_back = intercity_legs(check, OUT, IN)
    assert out == card_out and back["depart_at"] == card_back["depart_at"]

    # 장소 이름·정류장은 이 칸에 없다 (터미널만)
    assert set(out) == {"mode", "from_terminal", "to_terminal", "depart_at", "arrive_at", "fare"}


def test_missing_generation_or_leg_is_null(client, monkeypatch):  # noqa: F811
    code = start(client)["share_code"]
    monkeypatch.setattr(client.trips.places, "transit_routes", lambda region: [OUT, IN])
    # 타임라인에 시외 구간이 없으면 교통편이 있어도 null
    trip = client.get(f"/api/v1/trips/{code}").json()
    assert trip["outbound_bus"] is None and trip["return_bus"] is None
    # 코스 기록을 못 찾아도 여행 응답은 나간다
    client.trips.trips.load(code).generation_id = "00000000-0000-4000-8000-000000000999"
    r = client.get(f"/api/v1/trips/{code}")
    assert r.status_code == 200 and r.json()["outbound_bus"] is None


def test_intercity_legs_one_way_only(client):  # noqa: F811
    code = start(client)["share_code"]
    record = client.trips.trips.load(code)
    check = ValidationResult.model_validate(
        with_terminals(client.trips.trips.generation(record.generation_id)["checks"][0]))
    out, back = intercity_legs(check, OUT, None)
    assert out is not None and back is None
    assert intercity_legs(check, None, None) == (None, None)
