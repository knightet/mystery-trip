"""출발·도착 위치 고르기 (12/22): 대전 밖 출발, 대전에서 갈아타기, 고른 위치까지 가는 시간, 저장하지 않기."""

import json
import logging
from datetime import datetime, time, timedelta

import pytest
from agent_io import GenerateRequest

from app import config
from app.clock import KST
from app.repo import FakePlaceRepo
from app.repo.places import Departure, TransitRoute
from app.services import build_tools
from app.services.cards import planned_leave_at, return_leg
from app.services.generate import _for_ai, _reachable
from app.services.stub_planner import stub_generate_courses
from app.transit import build_travel_service
from app.validator.engine import TravelUnavailable, earliest_departure, latest_arrival
from app.validator.rides import END, START, plan_rides
from tests.test_contracts import component_validator
from tests.test_departure import CNU, FakeKakao, service
from tests.test_generate import body, client, plan, registry, repo, walk  # noqa: F401
from tests.test_trips import client as trip_client  # noqa: F401
from tests.test_trips import start, valid

HOME = {"lat": 36.3691, "lng": 127.3463}  # 충남대 근처


def hourly(first, last):
    return tuple(Departure(at=time(h), minutes=None, fare=None, days="") for h in range(first, last + 1))


def gongju(direction, a, b, runs):
    return TransitRoute(region="공주", direction=direction, mode="시외버스", from_terminal=a, to_terminal=b,
                        minutes=60, fare=6100, fare_is_estimate=False, first_departure=time(7),
                        last_departure=time(22), last_departure_next_day=False, departures=runs)


GO = gongju("가는 편", "대전복합터미널", "공주종합버스터미널", hourly(7, 22))
BACK = gongju("오는 편", "공주종합버스터미널", "대전복합터미널", hourly(7, 22))


@pytest.fixture
def wide(repo):  # noqa: F811
    """공주 노선까지 있는 저장소. 공주에는 장소가 없다."""
    routes = [*repo.transit_routes(), GO, BACK]
    return FakePlaceRepo(repo.places(verified_only=False), repo.holidays(), routes)


def request(origin="대전", back=None, points=(None, None), **kw):
    extra = {"start_region": origin, "end_region": back, "start_point": points[0], "end_point": points[1]}
    return GenerateRequest.model_validate({**body(**kw), **{k: v for k, v in extra.items() if v}})


def names(routes):
    return [(r.from_terminal, r.to_terminal) for r in routes]


# ---------------------------------------------------------------- 어떤 차를 타나
def test_rides_for_every_kind_of_trip(wide):
    def rides(*regions):
        return plan_rides(wide.transit_routes, *regions)

    out, back = ("대전서남부터미널", "부여시외버스터미널"), ("부여시외버스터미널", "대전서남부터미널")
    to_dj, from_dj = ("공주종합버스터미널", "대전복합터미널"), ("대전복합터미널", "공주종합버스터미널")
    r = rides("대전", "부여", "대전")
    assert (names(r.going), names(r.returning)) == ([out], [back])
    r = rides("대전", "대전", "대전")
    assert r.going == [] and r.returning == [] and r.complete
    r = rides("공주", "대전", "공주")
    assert (names(r.going), names(r.returning)) == ([to_dj], [from_dj]) and r.complete
    assert r.first is None and r.last is None
    r = rides("공주", "부여", "공주")  # 지역끼리는 대전에서 갈아탄다
    assert (names(r.going), names(r.returning)) == ([to_dj, out], [back, from_dj]) and r.complete
    r = rides("부여", "부여", "대전")  # 출발 지역 안에서 놀고 대전으로
    assert (names(r.going), names(r.returning)) == ([], [back])
    assert r.inbound.minutes == 87 and r.inbound.fare_is_estimate  # 빈 시간은 반대 방향 값으로, 추정 표시
    assert not rides("세종", "대전", "세종").complete  # 걸리는 시간을 모르면 만들지 않는다
    assert not rides("논산", "대전", "논산").complete  # 노선이 없음


def test_request_defaults_stay_daejeon():
    r = GenerateRequest.model_validate(body())
    assert (r.start_region, r.end_region, r.start_point, r.end_point) == ("대전", "대전", None, None)
    assert request("공주").end_region == "공주"  # 돌아올 곳을 안 고르면 출발한 곳으로


# ---------------------------------------------------------------- 일정·비용
def test_transfer_in_daejeon_is_timed_and_paid(wide):
    req = request("공주", start="07:30", end="21:00", budget=60000)
    tools = build_tools(wide, req, region="부여", travel=build_travel_service(wide, use_env=False))
    check = tools.validate_plan(plan(wide, "부여", "x", "국립부여박물관", "구드래돌쌈밥", "궁남지"))
    assert check.passed, check.failures
    moves = [t for t in check.timeline if t.kind == "MOVE"]
    ids = [(t.from_id, t.to_id) for t in moves]
    a, b = "terminal:대전복합터미널", "terminal:대전서남부터미널"
    assert ids[0] == ("terminal:공주종합버스터미널", a) and ids[1] == (a, b) and ids[2][0] == b
    assert ids[-3][1] == b and ids[-2] == (b, a) and ids[-1] == (a, "terminal:공주종합버스터미널")
    for x, y in zip(check.timeline, check.timeline[1:], strict=False):
        assert x.end_at <= y.start_at  # 시각이 거꾸로 가지 않는다
    assert moves[0].start_at.astimezone(KST).hour == 8  # 07:30 뒤 첫 차
    assert moves[-1].end_at <= req.return_by
    assert check.cost.transit >= 2 * (6100 + 9600) + 2 * 1500


def test_last_ride_home_limits_the_day(wide):
    """갈아탈 시간까지 빼면 못 돌아오는 일정은 RETURN으로 떨어진다."""
    stops = ("국립부여박물관", "구드래돌쌈밥", "궁남지")
    late = request("공주", start="07:30", end="17:00", budget=60000)
    travel = build_travel_service(wide, use_env=False)
    tools = build_tools(wide, late, region="부여", travel=travel)
    check = tools.validate_plan(plan(wide, "부여", "x", *stops))
    assert "RETURN" in {f.rule for f in check.failures}


def test_chosen_points_count_the_way_to_the_ride(wide):
    travel = build_travel_service(wide, use_env=False)
    near = request("대전", start="08:30", end="21:00", budget=60000)
    far = request("대전", points=(HOME, HOME), start="08:30", end="21:00", budget=60000)
    stops = plan(wide, "부여", "x", "국립부여박물관", "구드래돌쌈밥", "궁남지")
    a = build_tools(wide, near, region="부여", travel=travel)
    b = build_tools(wide, far, region="부여", travel=travel)
    ca, cb = a.validate_plan(stops), b.validate_plan(stops)
    assert ca.passed and cb.passed, (ca.failures, cb.failures)
    assert (cb.timeline[0].from_id, cb.timeline[-1].to_id) == (START, END)
    assert cb.timeline[-1].end_at <= far.return_by
    assert earliest_departure(b.data) > earliest_departure(a.data)
    assert latest_arrival(b.data) < latest_arrival(a.data) == near.return_by
    assert cb.leave_last_place_by <= ca.leave_last_place_by
    assert START not in travel.points  # 함께 쓰는 이동 서비스에 위치가 남지 않는다


def test_city_course_from_a_chosen_point(wide):
    req = request("대전", points=(HOME, HOME), start="10:00", end="20:00")
    tools = build_tools(wide, req, region="대전", travel=build_travel_service(wide, use_env=False))
    check = tools.validate_plan(plan(wide, "대전", "x", "이응노", "성심당", "대전근현대사"))
    assert check.passed, check.failures
    assert check.timeline[0].from_id == START and check.timeline[0].start_at == req.depart_after
    last = check.timeline[-1]
    assert last.to_id == END and check.leave_last_place_by == req.return_by - (last.end_at - last.start_at)


def test_city_course_without_a_point_starts_at_the_station(wide):
    """지역만 고르면 그 지역의 터미널·역에서 첫 장소까지 가는 시간을 센다 (12/23)."""
    travel = build_travel_service(wide, use_env=False)
    req = request("대전", start="10:00", end="20:00")
    stops = plan(wide, "대전", "x", "이응노", "성심당", "대전근현대사")
    check = build_tools(wide, req, region="대전", travel=travel).validate_plan(stops)
    assert check.passed, check.failures
    way = check.timeline[0]
    assert way.from_id == "terminal:대전역" and way.start_at == req.depart_after and way.end_at > way.start_at
    assert check.timeline[1].start_at >= way.end_at
    # 대전 밖이면 그 지역에서 돌아오는 차를 타는 곳
    req = request("부여", back="대전", start="09:00", end="20:00", budget=60000)
    stops = plan(wide, "부여", "x", "국립부여박물관", "구드래돌쌈밥", "궁남지")
    check = build_tools(wide, req, region="부여", travel=travel).validate_plan(stops)
    assert check.timeline[0].from_id == "terminal:부여시외버스터미널"
    # 차를 타고 가는 코스는 전과 같이 차에서 시작한다
    req = request("대전", start="08:30", end="21:00", budget=60000)
    data = build_tools(wide, req, region="부여", travel=travel).data
    assert data.start_terminal is None and data.outbound is not None


def test_unknown_way_to_the_first_place_is_left_out(wide):
    """터미널에서 첫 장소까지 걸리는 시간을 몰라도 코스는 떨어지지 않는다."""
    travel = build_travel_service(wide, use_env=False)

    def no_station(a, b, at):
        if a == "terminal:대전역":
            raise TravelUnavailable("좌표 없음")
        return travel(a, b, at)

    req = request("대전", start="10:00", end="20:00")
    check = build_tools(wide, req, region="대전", travel=no_station).validate_plan(
        plan(wide, "대전", "x", "이응노", "성심당", "대전근현대사"))
    assert check.passed and check.timeline[0].kind == "STAY"


def test_course_ends_at_the_station_when_only_a_region_is_chosen(wide):
    """지역만 고르면 마지막 장소에서 터미널·역까지 돌아가는 시간도 센다 (12/23)."""
    travel = build_travel_service(wide, use_env=False)
    city = ("대전", "대전", "대전", ("이응노", "성심당", "대전근현대사"), "terminal:대전역")
    # 대전에서 부여로 가서 부여에 남는다: 가는 차만 있고 돌아오는 차는 없다
    away = ("대전", "부여", "부여", ("국립부여박물관", "구드래돌쌈밥", "궁남지"),
            "terminal:부여시외버스터미널")
    for origin, region, back, stops, base in (city, away):
        req = request(origin, back=back, start="09:00", end="20:00", budget=60000)
        tools = build_tools(wide, req, region=region, travel=travel)
        check = tools.validate_plan(plan(wide, region, "x", *stops))
        assert check.passed, check.failures
        way = check.timeline[-1]
        assert tools.data.inbound is None and way.to_id == base and way.end_at > way.start_at
        assert check.leave_last_place_by == req.return_by - (way.end_at - way.start_at)
        # 마지막 장소는 제때 나왔지만 역에는 늦는 일정은 떨어진다
        close = req.model_copy(update={"return_by": way.end_at - timedelta(minutes=1)})
        late = build_tools(wide, close, region=region, travel=travel).validate_plan(
            plan(wide, region, "x", *stops))
        assert way.start_at < close.return_by and [f.rule for f in late.failures] == ["RETURN"]


def test_no_station_at_the_end_of_other_courses(wide):
    """돌아오는 차가 있거나 도착 위치를 골랐으면 전과 같다."""
    travel = build_travel_service(wide, use_env=False)
    bus = build_tools(wide, request("대전", start="08:30", end="21:00"), region="부여", travel=travel).data
    point = build_tools(wide, request("대전", points=(HOME, HOME)), region="대전", travel=travel).data
    assert bus.end_terminal is None and bus.inbound is not None and point.end_terminal is None


def test_unknown_way_back_to_the_station_is_left_out(wide):
    travel = build_travel_service(wide, use_env=False)

    def no_station(a, b, at):
        if b == "terminal:대전역":
            raise TravelUnavailable("좌표 없음")
        return travel(a, b, at)

    req = request("대전", start="10:00", end="20:00")
    check = build_tools(wide, req, region="대전", travel=no_station).validate_plan(
        plan(wide, "대전", "x", "이응노", "성심당", "대전근현대사"))
    assert check.passed and check.timeline[-1].kind == "STAY"
    assert check.leave_last_place_by == req.return_by


def test_two_times_to_leave_the_last_place(wide):
    """계획한 차를 타려면 떠날 시각과, 귀가 시각 안의 마지막 차를 타려면 떠날 시각은 다르다."""
    req = request("대전", start="08:30", end="21:00", budget=60000)
    tools = build_tools(wide, req, region="부여", travel=build_travel_service(wide, use_env=False))
    check = tools.validate_plan(plan(wide, "부여", "x", "국립부여박물관", "구드래돌쌈밥", "궁남지"))
    inbound = tools.data.inbound
    bus, at = return_leg(check, inbound), planned_leave_at(check, inbound)
    stay = [t for t in check.timeline if t.kind == "STAY"][-1]
    way = next(t for t in check.timeline if t.kind == "MOVE" and t.from_id == stay.place_id)
    assert stay.end_at <= at < bus.start_at
    assert at + (way.end_at - way.start_at) <= bus.start_at
    assert planned_leave_at(check, None) is None


# ---------------------------------------------------------------- 지역 고르기 · AI에 주는 조건
def test_only_places_one_can_get_back_from(wide, client):  # noqa: F811
    client.deps.travel = build_travel_service(wide, use_env=False)
    regions = ["대전", "부여", "세종", "공주"]
    day = {"start": "07:00", "end": "23:59", "budget": 60000}
    # 세종은 걸리는 시간을 몰라 빠지고, 공주는 이 데이터에 장소가 없어 코스가 안 나온다
    assert list(_reachable(client.deps, request("공주", **day), wide, regions).reach) == ["대전", "부여"]
    short = {**day, "start": "08:30", "end": "13:00"}
    # 시간이 짧아 공주 안만 되는데 장소가 없다 → 비어 있다 (AI를 기다리지 않고 바로 NO_COURSE)
    assert list(_reachable(client.deps, request("공주", **short), wide, regions).reach) == []
    poor = {**day, "budget": 20000}
    assert list(_reachable(client.deps, request("공주", **poor), wide, regions).reach) == ["대전"]


def test_a_region_with_one_course_is_enough(wide, client, monkeypatch):  # noqa: F811
    """모자마다 지역이 다르니 코스가 하나만 나오는 지역도 남긴다 (12/23). 하나도 없는 지역은 뺀다."""
    from agent_io import PlanResult

    from app.reachability import Reach

    made = {"대전": 1, "부여": 3, "세종": 2, "공주": 0}

    def fake(req, tools):
        n = made[tools.region]
        return PlanResult(ok=n == 3, plans=[plan(wide, "부여", "x", "궁남지")] * n, attempts=1)

    monkeypatch.setattr("app.services.stub_planner.stub_generate_courses", fake)
    monkeypatch.setattr("app.services.generate.judge",
                        lambda data, complete: Reach(data.region, "EASY", data.request.intensity, "x"))

    def left(*regions):
        return list(_reachable(client.deps, request("공주"), wide, list(regions)).reach)

    assert left("공주", "대전", "부여", "세종") == ["대전", "부여", "세종"]  # 순서는 그대로
    assert left("대전", "공주", "부여") == ["부여", "대전"]  # 2곳이면 모자 둘을 맡을 수 있는 지역이 앞
    assert left("공주") == []  # 하나도 안 나오면 AI에 맡기지 않는다


def test_ai_is_told_the_region_of_the_last_ride_but_never_the_point(wide):
    req = request("공주", points=(HOME, HOME), start="07:00", end="21:00", budget=60000)
    travel = build_travel_service(wide, use_env=False)
    asked, tools = _for_ai(req, build_tools(wide, req, region="부여", travel=travel))
    assert asked.start_region == "대전" and asked.start_point is None and asked.end_point is None
    assert asked.depart_after > req.depart_after and asked.return_by < req.return_by
    assert tools.list_candidates(asked) and tools.data.request is req
    asked, _ = _for_ai(req, build_tools(wide, req, region="대전", travel=travel))
    assert asked.start_region == "공주"


def test_prompt_names_the_start_region(wide):
    from app.agent.prompt import render_prompts

    req = request("공주", start="09:00", end="20:00")
    cands = build_tools(wide, req, region="대전", travel=walk).list_candidates(req)
    said = render_prompts(req, cands, "대전")
    assert "출발: 공주 09:00" in said.user and "공주에서 출발해" in said.system
    usual = render_prompts(request(start="09:00", end="20:00"), cands, "대전")
    assert "출발: 대전 09:00" in usual.user and "대전에서 출발해" in usual.system


# ---------------------------------------------------------------- API
def ask(client, repo, req):  # noqa: F811
    client.deps.conn, client.deps.travel = repo, build_travel_service(repo, use_env=False)
    client.deps.pipeline = stub_generate_courses
    return client.post("/api/v1/courses/generate", json=req)


def test_generate_from_gongju_back_to_gongju(client, wide, registry, monkeypatch, caplog):  # noqa: F811
    monkeypatch.setenv("DEMO_REGION", "부여")
    req = {**body(start="07:00", end="23:59", budget=60000), "start_region": "공주", "end_region": "공주",
           "start_point": {"lat": 36.4567, "lng": 127.1234}, "end_point": {"lat": 36.4567, "lng": 127.1234}}
    with caplog.at_level(logging.DEBUG):
        r = ask(client, wide, req)
    assert r.status_code == 200, r.text
    assert component_validator(registry, "GenerateResponse").is_valid(r.json())
    for card in r.json()["cards"]:
        assert card["region"] == "부여" and card["depart_terminal"] == "공주종합버스터미널"
        assert [x["to_terminal"] for x in card["outbound_rides"]] == ["대전복합터미널", "부여시외버스터미널"]
        assert [x["to_terminal"] for x in card["return_rides"]] == ["대전서남부터미널", "공주종합버스터미널"]
        first = card["outbound_rides"][0]
        assert card["outbound_bus"]["depart_at"] == first["depart_at"] and card["booking_recommended"]
    kept = json.dumps(list(client.deps.store.rows.values()), ensure_ascii=False, default=str)
    assert "공주" in kept  # 지역은 여행 화면에 쓰려고 남긴다
    for text in (kept, r.text, caplog.text):  # 고른 위치의 좌표는 어디에도 없다
        assert "36.4567" not in text and "127.1234" not in text


def test_nowhere_to_go_is_no_course(client, wide, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DEMO_REGION", "부여")
    r = ask(client, wide, {**body(start="10:00", end="14:00"), "start_region": "공주"})
    assert r.status_code == 422 and r.json()["code"] == "NO_COURSE"


def test_unknown_region_is_refused(client, wide):  # noqa: F811
    for key in ("start_region", "end_region"):
        r = ask(client, wide, {**body(), key: "울산"})
        assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"


# ---------------------------------------------------------------- 출발·도착 위치 찾기
GONGJU_CNU = {"place_name": "공주대학교", "address_name": "충남 공주시 신관동 1", "road_address_name": "",
              "x": "127.14", "y": "36.47"}
GANGNEUNG = {"place_name": "강릉 어딘가", "address_name": "강원특별자치도 강릉시 1", "road_address_name": "",
             "x": "128.8961", "y": "37.7645"}


class Places(FakeKakao):
    """키워드 결과가 없으면 주소 검색, 좌표 → 동네 주소까지 흉내 낸다."""

    def __init__(self, docs=(), addresses=(), area="대전광역시 유성구 궁동"):
        super().__init__(docs)
        self.addresses, self.area = list(addresses), area

    def __call__(self, req):
        import httpx

        name = req.url.path.rsplit("/", 1)[-1]
        if name == "address.json":
            self.calls.append((name, dict(req.url.params)))
            return httpx.Response(200, json={"documents": self.addresses})
        if name == "coord2regioncode.json":
            self.calls.append((name, dict(req.url.params)))
            docs = [{"region_type": "H", "address_name": "행정동"},
                    {"region_type": "B", "address_name": self.area}]
            return httpx.Response(200, json={"documents": docs if self.area else []})
        return super().__call__(req)


def places(c, req, registry):  # noqa: F811
    r = c.post("/api/v1/base-places", json=req)
    assert r.status_code == 200, r.text
    valid(registry, "BasePlacesResponse", r.json())
    return r.json()


def test_places_to_start_from(trip_client, registry, caplog):  # noqa: F811
    trip_client.trips.route, fake = service(Places([GANGNEUNG, CNU, GONGJU_CNU]))
    with caplog.at_level(logging.INFO):
        got = places(trip_client, {"query": "대학교"}, registry)["places"]
    assert [(p["name"], p["region"]) for p in got] == [
        ("충남대학교 대덕캠퍼스", "대전"), ("공주대학교", "공주"), ("강릉 어딘가", None)]
    assert [set(p) >= {"nearby"} for p in got] == [False, False, True]  # 고를 수 없는 곳에만 가까운 출발지
    assert "대학교" not in caplog.text and "36.47" not in caplog.text
    trip_client.trips.route, fake = service(Places([], [{**GONGJU_CNU, "place_name": None}]))
    got = places(trip_client, {"query": "신관동 1"}, registry)["places"]  # 주소로 찾기
    assert got[0]["name"] == "충남 공주시 신관동 1" and fake.names() == ["keyword.json", "address.json"]


def test_nearest_starts_from_anywhere(trip_client, registry):  # noqa: F811
    """목록에 없는 곳에서도 어디서 떠나면 되는지 가까운 순서로 알려 준다 (12/24)."""
    def near(area, lat, lng):
        trip_client.trips.route, _ = service(Places(area=area))
        place = places(trip_client, {"lat": lat, "lng": lng}, registry)["places"][0]
        assert place["region"] is None
        return place.get("nearby")

    got = near("강원특별자치도 강릉시 교동", 37.7645, 128.8961)
    assert len(got) == 3 and got[0] == {"region": "정선", "terminal": "민둥산역", "km": 59}
    assert [n["km"] for n in got] == sorted(n["km"] for n in got)
    ulsan = near("울산광역시 남구 삼산동", 35.5384, 129.3114)
    assert {n["region"] for n in ulsan} == {"밀양", "부산", "창원"}
    assert near("경기도 광주시 경안동", 37.4095, 127.2574)[0]["region"] != "광주"
    # 배를 타야 하는 섬에서는 가까운 역을 알려 줘도 쓸 수 없다
    assert near("제주특별자치도 제주시 연동", 33.489, 126.4983) is None
    assert near("경상북도 울릉군 울릉읍", 37.4844, 130.9057) is None


def test_every_start_has_a_station_on_the_map():
    from app.transit.loader import load_terminal_points

    stations = config.start_stations()
    assert list(stations) and set(stations) == set(config.start_regions())
    assert {f"terminal:{t}" for t in stations.values()} <= set(load_terminal_points())


def test_place_from_the_phone(trip_client, registry):  # noqa: F811
    trip_client.trips.route, fake = service(Places())
    got = places(trip_client, HOME, registry)["places"]
    area = "대전광역시 유성구 궁동"
    assert got == [{"name": area, "address": area, "region": "대전", **HOME}]
    trip_client.trips.route, _ = service(Places(area=None))
    assert places(trip_client, HOME, registry) == {"reason": "NOT_FOUND", "places": []}
    trip_client.trips.route, _ = service(Places())
    assert places(trip_client, {"query": "없는 곳"}, registry)["reason"] == "NOT_FOUND"
    trip_client.trips.route = None
    assert places(trip_client, HOME, registry)["reason"] == "NO_KEY"
    assert trip_client.post("/api/v1/base-places", json={}).status_code == 422


# ---------------------------------------------------------------- 돌아가는 길
def test_way_home_from_the_last_place(trip_client, registry):  # noqa: F811
    trip_client.trips.route, fake = service()
    code = start(trip_client)["share_code"]
    url = f"/api/v1/trips/{code}/return-route"
    r = trip_client.post(url, json=HOME).json()
    valid(registry, "ReturnRoute", r)
    assert r["reason"] == "NO_ORIGIN" and fake.calls == []  # 아직 아무 데도 도착하지 않음
    trip_client.post(f"/api/v1/trips/{code}/steps/1/arrive", json={})
    r = trip_client.post(url, json=HOME).json()
    valid(registry, "ReturnRoute", r)
    assert r["available"] and r["from_terminal"] is None and r["arrive_at"] is None
    r = trip_client.post(url, json={"query": "충남대"}).json()
    assert r["available"] and r["dest_name"] == "충남대학교 대덕캠퍼스"
    assert trip_client.post(url, json={"lat": 37.5, "lng": 126.9}).json()["reason"] == "TOO_FAR"
    trip_client.trips.route, _ = service(FakeKakao(docs=[GANGNEUNG]))
    assert trip_client.post(url, json={"query": "부산"}).json()["reason"] == "PLACE_NOT_FOUND"


def test_trip_keeps_regions_and_rides(client, wide, monkeypatch, registry):  # noqa: F811
    """만든 여행: 갈아타는 차가 모두 나오고, 첫 차 타는 곳은 출발 지역 쪽, 돌아가는 길은 마지막 차에서."""
    from app.main import app
    from app.repo.trips import MemoryTripRepo
    from app.routes import get_trip_deps
    from app.services.trips import TripDeps

    monkeypatch.setenv("DEMO_REGION", "부여")
    req = {**body(start="07:30", end="21:00", budget=60000), "start_region": "공주", "end_region": "대전"}
    made = ask(client, wide, req).json()
    svc, fake = service(FakeKakao(docs=[GONGJU_CNU]))
    points = {"terminal:공주종합버스터미널": (36.4694, 127.1343),
              "terminal:대전서남부터미널": (36.3223, 127.3893),
              "terminal:부여시외버스터미널": (36.2797, 126.9117)}
    deps = TripDeps(trips=MemoryTripRepo(client.deps.store), places=wide, route=svc, terminal_points=points)
    app.dependency_overrides[get_trip_deps] = lambda: deps
    data = client.post("/api/v1/trips", json={"generation_id": made["generation_id"], "plan_index": 0,
                                              "reveal_mode": "FULL"}).json()
    trip = data["trip"]
    valid(registry, "TripPublic", trip)
    assert (trip["start_region"], trip["end_region"], trip["region"]) == ("공주", "대전", "부여")
    assert len(trip["outbound_rides"]) == 2 and len(trip["return_rides"]) == 1
    assert trip["outbound_bus"]["from_terminal"] == "공주종합버스터미널"
    assert trip["return_bus"]["from_terminal"] == "부여시외버스터미널"
    assert trip["planned_leave_at"] < trip["return_rides"][0]["depart_at"]
    code = data["share_code"]
    r = client.post(f"/api/v1/trips/{code}/departure-route", json={"query": "공주대"}).json()
    assert r["available"] and r["origin_name"] == "공주대학교" and r["to_terminal"] == "공주종합버스터미널"
    home = client.post(f"/api/v1/trips/{code}/return-route", json={"lat": 36.33, "lng": 127.40}).json()
    valid(registry, "ReturnRoute", home)
    assert home["available"] and home["from_terminal"] == "대전서남부터미널"
    assert home["depart_at"] == trip["return_rides"][0]["arrive_at"]
    took = datetime.fromisoformat(home["arrive_at"]) - datetime.fromisoformat(home["depart_at"])
    assert took == timedelta(minutes=home["total_minutes"])


def test_old_generation_without_regions_is_daejeon(trip_client):  # noqa: F811
    trip = start(trip_client)["trip"]
    assert (trip["start_region"], trip["end_region"]) == ("대전", "대전")
    assert trip["outbound_rides"] == [] and trip["return_rides"] == []
    assert trip["planned_leave_at"] is None
