"""대전 안 출발 길 안내: POST /trips/{code}/departure-route (12/22)."""

import copy
import json
import logging
from datetime import datetime, timedelta

import httpx
import pytest

from app import config
from app.repo.places import TransitRoute
from app.transit.kakao_local import KakaoLocalClient, pick_in, region_of
from app.transit.kakao_route import KakaoRouteClient
from app.transit.route import RouteService
from tests.test_contracts import openapi, registry  # noqa: F401
from tests.test_step_route import KEY, TRANSIT, WALK, A, Clock
from tests.test_trips import client, repo, start, valid  # noqa: F401

QUERY = "충남대학교"
CNU = {"place_name": "충남대학교 대덕캠퍼스", "address_name": "대전 유성구 궁동 220",
       "road_address_name": "대전 유성구 대학로 99", "x": "127.3463", "y": "36.3691"}
CHEONAN_CNU = {"place_name": "충남대학교 천안 어딘가", "address_name": "충남 천안시 동남구 1",
               "road_address_name": "", "x": "127.15", "y": "36.81"}
TERMINAL = (36.350391, 127.436688)
OUT = TransitRoute(region="대전", direction="가는 편", mode="시외버스", from_terminal="대전복합터미널",
                   to_terminal="공주종합버스터미널", minutes=60, fare=6100, fare_is_estimate=False,
                   first_departure=None, last_departure=None, last_departure_next_day=False)


class FakeKakao:
    """카카오 검색·길찾기 MockTransport. 받은 요청(주소 끝·파라미터)을 기록한다."""

    def __init__(self, docs=(CNU,), status=200):
        self.docs, self.status, self.calls = list(docs), status, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        self.calls.append((name, dict(request.url.params)))
        if name == "keyword.json":
            if self.status != 200:
                return httpx.Response(self.status, json={"code": -500})
            return httpx.Response(200, json={"documents": self.docs})
        return httpx.Response(200, json=TRANSIT if name == "publictraffic" else WALK)

    def names(self):
        return [n for n, _ in self.calls]


def service(fake=None, **rule_overrides):
    fake = fake or FakeKakao()
    rules = {**config.rules(), **rule_overrides}
    http = httpx.Client(transport=httpx.MockTransport(fake))
    svc = RouteService(KakaoRouteClient(KEY, 8, http=http), rules=lambda: rules, clock=Clock(),
                       local=KakaoLocalClient(KEY, 8, http=http))
    return svc, fake


def with_terminals(check: dict) -> dict:
    """검증 타임라인 앞에 첫 차(대전복합터미널 → 공주) 이동을 붙인다. 실제 지역 코스 모양."""
    first = datetime.fromisoformat(check["timeline"][0]["start_at"])
    go = {**check["timeline"][0], "kind": "MOVE", "from_id": "terminal:대전복합터미널",
          "to_id": "terminal:공주종합버스터미널", "mode": "시외버스", "place_id": None,
          "start_at": (first - timedelta(minutes=70)).isoformat(),
          "end_at": (first - timedelta(minutes=10)).isoformat()}
    return {**check, "timeline": [go, *check["timeline"]]}


def post(client, code, body):  # noqa: F811
    return client.post(f"/api/v1/trips/{code}/departure-route", json=body)


# ---------------------------------------------------------------- 대전 시내 코스: 1번 장소까지
def test_city_course_query_to_first_place(client, registry, caplog):  # noqa: F811
    client.trips.route, fake = service()
    code = start(client)["share_code"]
    with caplog.at_level(logging.INFO):
        r = post(client, code, {"query": QUERY})
    assert r.status_code == 200, r.text
    route = r.json()
    valid(registry, "DepartureRoute", route)
    assert route["available"] and route["provider"] == "KAKAO"
    assert route["origin_name"] == "충남대학교 대덕캠퍼스" and route["to_terminal"] is None
    assert fake.names()[:2] == ["keyword.json", "publictraffic"]
    assert set(fake.names()[2:]) <= {"walk"}  # 도보 구간은 카카오 도보 경로로 (#95)
    assert fake.calls[0][1]["query"] == QUERY
    params = fake.calls[1][1]
    assert (float(params["start_y"]), float(params["start_x"])) == (36.3691, 127.3463)  # 검색 결과
    assert (float(params["end_y"]), float(params["end_x"])) == A  # 1번 장소 (이응노미술관)
    first = client.trips.trips.load(code).step(1)
    arrive_by = datetime.fromisoformat(route["arrive_by"])
    assert arrive_by == first.planned_arrive_at
    assert datetime.fromisoformat(route["leave_by"]) == arrive_by - timedelta(minutes=route["total_minutes"])
    text = json.dumps(route, ensure_ascii=False)
    for word in ("이응노", "시립미술관", "seq"):  # 1번 장소 이름·하차 정류장은 응답에 없다
        assert word not in text, word
    # 출발지 글자·좌표는 로그와 여행 기록에 남지 않는다
    assert QUERY not in caplog.text and "36.3691" not in caplog.text and KEY not in caplog.text
    record = json.dumps(client.trips.trips.load(code).__dict__, default=str, ensure_ascii=False)
    assert "충남대" not in record and "36.3691" not in record


def test_coords_skip_search(client):  # noqa: F811
    client.trips.route, fake = service()
    code = start(client)["share_code"]
    route = post(client, code, {"lat": 36.3691, "lng": 127.3463}).json()
    assert route["available"] and route["origin_name"] is None
    assert fake.names()[0] == "publictraffic" and "keyword.json" not in fake.names()


def test_outside_daejeon(client):  # noqa: F811
    client.trips.route, fake = service(FakeKakao(docs=[CHEONAN_CNU]))
    code = start(client)["share_code"]
    r = post(client, code, {"query": QUERY}).json()
    assert (r["available"], r["reason"], r["legs"], r["leave_by"]) == (False, "ORIGIN_NOT_FOUND", [], None)
    assert fake.names() == ["keyword.json"]  # 길찾기는 부르지 않음
    fake.calls.clear()
    r = post(client, code, {"lat": 36.81, "lng": 127.15}).json()  # 천안 좌표
    assert r["reason"] == "TOO_FAR" and fake.calls == []


def test_pick_in_skips_other_cities():
    hit = pick_in([CHEONAN_CNU, {**CNU, "road_address_name": ""}, {"place_name": "x"}], "대전")
    assert hit.name == "충남대학교 대덕캠퍼스" and hit.point == (36.3691, 127.3463)  # 도로명 없으면 지번 주소
    assert pick_in([CHEONAN_CNU], "대전") is None and pick_in([], "대전") is None


@pytest.mark.parametrize("address, region", [
    ("대전 유성구 궁동 220", "대전"), ("대전광역시 유성구 궁동", "대전"),
    ("세종특별자치시 한누리대로 2130", "세종"),
    ("충남 공주시 신관동 1", "공주"), ("충청남도 공주시 신관동", "공주"), ("충북 청주시 흥덕구 1", "청주"),
    ("전북특별자치도 무주군 무주읍", "무주"), ("충남 금산군 금산읍", "금산"),
    ("충남 천안시 동남구 1", "천안"), ("충남 아산시 온천동 1", None), ("서울 중구 세종대로 110", "서울"),
    ("부산 중구 1", "부산"), ("경기 광주시 1", None),
    ("충남 부여군 옥천리", "부여"), ("대전", "대전"), ("충남", None), ("", None)])
def test_region_of_address(address, region):
    assert region_of(address, config.start_regions()) == region


def test_no_key_and_kakao_error(client):  # noqa: F811
    code = start(client)["share_code"]
    client.trips.route = None
    assert post(client, code, {"query": QUERY}).json()["reason"] == "NO_KEY"
    assert post(client, code, {"lat": 36.3691, "lng": 127.3463}).json()["reason"] == "NO_KEY"
    client.trips.route, _ = service(FakeKakao(status=500))
    assert post(client, code, {"query": QUERY}).json()["reason"] == "UPSTREAM_ERROR"
    client.trips.route, _ = service(kakao_route_daily_cap=0)
    assert post(client, code, {"query": QUERY}).json()["reason"] == "LIMIT"


def test_city_course_after_first_arrival_is_conflict(client):  # noqa: F811
    client.trips.route, fake = service()
    code = start(client)["share_code"]
    client.post(f"/api/v1/trips/{code}/steps/1/arrive")
    r = post(client, code, {"query": QUERY})
    assert (r.status_code, r.json()["code"]) == (409, "STEP_NOT_OPEN") and fake.calls == []


def test_body_must_be_query_or_coords(client):  # noqa: F811
    client.trips.route, fake = service()
    code = start(client)["share_code"]
    for bad in ({}, {"query": ""}, {"lat": 36.3}, {"query": "a", "lat": 36.3, "lng": 127.3}, {"home": "x"}):
        assert post(client, code, bad).status_code == 422, bad
    assert post(client, "NOPE1234", {"query": QUERY}).status_code == 404
    assert fake.calls == []


# ---------------------------------------------------------------- 지역 코스: 첫 차 타는 곳까지
def test_region_course_goes_to_terminal(client, registry, monkeypatch):  # noqa: F811
    client.trips.route, fake = service()
    client.trips.terminal_points = {"terminal:대전복합터미널": TERMINAL}
    data = start(client)
    code = data["share_code"]
    record = client.trips.trips.load(code)
    gen = client.trips.trips.generation(record.generation_id)
    gen["checks"] = [with_terminals(c) for c in gen["checks"]]
    monkeypatch.setattr(client.trips.places, "transit_routes", lambda region: [OUT])

    route = post(client, code, {"query": QUERY}).json()
    valid(registry, "DepartureRoute", route)
    assert route["available"] and route["to_terminal"] == "대전복합터미널"
    params = next(p for n, p in fake.calls if n == "publictraffic")
    assert (float(params["end_y"]), float(params["end_x"])) == TERMINAL
    depart = next(t["start_at"] for t in gen["checks"][record.plan_index]["timeline"]
                  if t["from_id"] == "terminal:대전복합터미널")
    buffer = config.rules()["departure_buffer_min"]
    want = datetime.fromisoformat(depart) - timedelta(minutes=buffer)
    assert datetime.fromisoformat(route["arrive_by"]) == want

    client.trips.terminal_points = {}  # 터미널 좌표가 없으면
    assert post(client, code, {"query": QUERY}).json()["reason"] == "NO_COORDS"


@pytest.mark.parametrize("mode,shown", [("FULL", True), ("PARTIAL", False), ("RANDOM", False)])
def test_first_place_name_masked_unless_full(client, monkeypatch, mode, shown):  # noqa: F811
    """1번 장소 이름이 든 정류장 글자: FULL 여행만 그대로, 나머지는 ○ (StepRoute와 같은 규칙, #96)."""
    body = copy.deepcopy(TRANSIT)
    bus = next(st for st in body["routes"][0]["steps"] if st["properties"]["type"] == "BUS")
    bus["properties"]["stops"][0]["name"] = "이응노미술관 앞"
    monkeypatch.setattr("tests.test_departure.TRANSIT", body)
    client.trips.route, _ = service()
    code = start(client, mode)["share_code"]
    route = post(client, code, {"query": QUERY}).json()
    board = next(lg["board_stop"] for lg in route["legs"] if lg["mode"] == "BUS")
    assert ("이응노" in board) is shown, board
