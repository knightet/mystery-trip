"""B9-2 열린 단계 길 안내: 녹화한 카카오 길찾기 응답(fixtures, 12/21 실제 호출)으로. 네트워크·DB 없음.

흐름은 test_trips와 같은 코스 (이응노미술관 → 성심당 본점(하차 '중앙로역') → 상소동).
녹화한 대중교통 경로: 618번 버스(대전예술의전당) → 도보 환승 → 1호선(정부청사 → 마지막 하차 '중앙로').
"""

import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from app import config
from app.clock import KST
from app.repo import FakePlaceRepo
from app.repo.trips import MemoryTripRepo, StepRecord, TripRecord
from app.services.trips import TripDeps, serialize_route, step_route
from app.transit.kakao_route import KakaoRouteClient, RawLeg
from app.transit.route import RouteResult, RouteService
from tests.test_contracts import openapi, registry  # noqa: F401
from tests.test_trips import client, repo, start, valid  # noqa: F401

FIXTURES = Path(__file__).parent / "fixtures"
TRANSIT = json.loads((FIXTURES / "kakao_publictraffic.json").read_text(encoding="utf-8"))
WALK = json.loads((FIXTURES / "kakao_walk.json").read_text(encoding="utf-8"))
NOW = datetime(2026, 12, 22, 10, 0, tzinfo=KST)
KEY = "test-key-not-real"
A, B = (36.366868, 127.387019), (36.327685, 127.427224)  # 이응노미술관, 성심당 본점 (fixture 좌표)


class FakeKakao:
    """httpx MockTransport: 주소별 응답. 받은 요청(주소 끝·파라미터·헤더)을 기록한다."""

    def __init__(self, transit=TRANSIT, walk=WALK, status=200):
        self.transit, self.walk, self.status, self.calls = transit, walk, status, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        self.calls.append((name, dict(request.url.params), dict(request.headers)))
        if isinstance(self.status, Exception):
            raise self.status
        body = self.transit if name == "publictraffic" else self.walk
        return httpx.Response(self.status, json=body)

    def names(self):
        return [n for n, _, _ in self.calls]


class Clock:
    def __init__(self, now=NOW):
        self.now = now

    def __call__(self):
        return self.now


def service(fake=None, clock=None, **rule_overrides):
    fake = fake or FakeKakao()
    rules = {**config.rules(), **rule_overrides}
    http = httpx.Client(transport=httpx.MockTransport(fake))
    svc = RouteService(KakaoRouteClient(KEY, 8, http=http), rules=lambda: rules, clock=clock or Clock())
    return svc, fake


def at_step2(client):  # noqa: F811
    """1단계에 도착하고 미션은 건너뛰어 2단계(성심당 본점)가 OPEN인 상태."""
    code = start(client)["share_code"]
    base = f"/api/v1/trips/{code}"
    m1 = client.post(f"{base}/steps/1/arrive").json()["step"]["missions"][0]["mission_id"]
    client.post(f"{base}/steps/1/mission", json={"mission_id": m1, "action": "SKIP"})
    return code, base


# ---------------------------------------------------------------- API
def test_route_for_open_step_hides_alight_stop(client, registry, caplog):  # noqa: F811
    client.trips.route, fake = service()
    code, base = at_step2(client)
    with caplog.at_level(logging.INFO):
        r = client.get(f"{base}/steps/2/route")
    assert r.status_code == 200, r.text
    route = r.json()
    valid(registry, "StepRoute", route)
    assert route["available"] and route["provider"] == "KAKAO" and route["attribution"] is None
    # 출발점 → 첫 정류장, 마지막 정류장 → 장소는 카카오 도보 경로로 잇는다 (12/22: 직선 대신 실제 길)
    assert [lg["mode"] for lg in route["legs"]] == ["WALK", "BUS", "WALK", "SUBWAY", "WALK"]
    head, tail = route["legs"][0], route["legs"][-1]
    assert head["minutes"] == tail["minutes"] == 10 and len(head["path"]) > 2  # kakao_walk.json 578초
    # 합계는 카카오 totalTime(35분)과 구간 합 중 큰 값, 요금은 fare.value
    assert route["total_minutes"] == sum(lg["minutes"] for lg in route["legs"]) and route["fare"] == 1550
    bus, sub = route["legs"][1], route["legs"][3]
    assert (bus["line"], bus["board_stop"], bus["stops"]) == ("618", "대전예술의전당", 2)
    assert bus["headway_min"] is None  # 카카오는 배차 간격을 주지 않는다
    assert (sub["line"], sub["board_stop"], sub["stops"]) == ("1호선", "정부청사", 7)
    assert route["legs"][0]["path"][0] == list(A)  # 출발점 = 마지막으로 도착한 장소(이응노미술관)
    assert route["legs"][-1]["path"][-1] == list(B)  # 끝 = 열린 장소 좌표
    for leg in route["legs"]:  # [위도, 경도] (카카오 원본은 [경도, 위도])
        assert all(36 < lat < 37 and 127 < lng < 128 for lat, lng in leg["path"])
    text = json.dumps(route, ensure_ascii=False)
    # 장소 이름·마지막 하차 정류장('중앙로')·안내 문장·landingURL이 응답 어디에도 없다
    for word in ("성심당", "중앙로", "landing", "guidance", "도보로 이동", "map.kakao.com", "alight"):
        assert word not in text, word
    # 카카오에는 도착지 이름을 보내지 않고, 출발은 직전 장소 좌표 (사용자 위치 아님)
    assert fake.names() == ["publictraffic", "walk", "walk"]  # 길찾기 1 + 도보 조각 2 (앞·뒤)
    params, headers = fake.calls[0][1], fake.calls[0][2]
    assert "e_name" not in params and "s_name" not in params
    assert (float(params["start_y"]), float(params["start_x"])) == A
    assert (float(params["end_y"]), float(params["end_x"])) == B
    assert headers["authorization"] == f"KakaoAK {KEY}"
    # 로그에 키·좌표·정류장 이름이 없다
    assert KEY not in caplog.text and "127.38" not in caplog.text and "대전예술의전당" not in caplog.text
    # 여행 기록에도 경로가 남지 않는다
    assert "대전예술의전당" not in json.dumps(client.trips.trips.load(code).step(2).__dict__, default=str,
                                            ensure_ascii=False)


def test_route_only_for_open_step(client):  # noqa: F811
    client.trips.route, fake = service()
    code = start(client)["share_code"]
    base = f"/api/v1/trips/{code}"
    r = client.get(f"{base}/steps/2/route")
    assert (r.status_code, r.json()["code"]) == (409, "STEP_LOCKED")  # 잠긴 단계는 경로 없음
    client.post(f"{base}/steps/1/arrive")
    r = client.get(f"{base}/steps/1/route")
    assert (r.status_code, r.json()["code"]) == (409, "STEP_NOT_OPEN")  # 도착한 뒤
    assert client.get(f"{base}/steps/9/route").json()["code"] == "STEP_NOT_FOUND"
    assert fake.calls == []


def test_first_step_in_daejeon_has_no_origin(client):  # noqa: F811
    client.trips.route, fake = service()
    code = start(client)["share_code"]
    r = client.get(f"/api/v1/trips/{code}/steps/1/route")
    assert r.status_code == 200
    assert r.json() == {"seq": 1, "available": False, "reason": "NO_ORIGIN", "provider": "NONE",
                        "attribution": None, "total_minutes": None, "fare": None, "legs": []}
    assert fake.calls == []


def test_skipped_place_is_not_the_origin(client):  # noqa: F811
    """앞 장소를 건너뛰면(가지 않음) 그 장소가 아니라 마지막으로 도착한 곳에서 출발한다."""
    client.trips.route, fake = service()
    code = start(client)["share_code"]
    base = f"/api/v1/trips/{code}"
    client.post(f"{base}/advance")  # 1단계(이응노미술관)를 도착하지 않고 건너뜀 → 2단계 OPEN
    r = client.get(f"{base}/steps/2/route").json()
    assert (r["available"], r["reason"]) == (False, "NO_ORIGIN")  # 대전 시내: 앞에 도착한 곳이 없음
    assert fake.calls == []
    m2 = client.post(f"{base}/steps/2/arrive").json()["step"]["missions"][0]["mission_id"]
    client.post(f"{base}/steps/2/mission", json={"mission_id": m2, "action": "SKIP"})
    client.get(f"{base}/steps/3/route")
    params = [p for n, p, _ in fake.calls if n == "publictraffic"][-1]
    trip = client.trips.trips.load(code)
    assert (float(params["start_y"]), float(params["start_x"])) == (trip.step(2).lat, trip.step(2).lng)


def test_skipped_middle_step_starts_from_last_arrived():
    """1 도착(미션 건너뜀) → 2 도착 안 하고 건너뜀 → 3 열림: 출발은 1번 장소."""
    s1 = _step(seq=1, status="SKIPPED", lat=A[0], lng=A[1])
    s2, s3 = _step(seq=2, status="SKIPPED"), _step(seq=3)
    s1.arrived_at = NOW  # 1번은 도착하고 미션만 건너뜀, 2번은 도착하지 않고 건너뜀
    trip = _trip([s1, s2, s3], region="대전", current=3)
    repo_ = MemoryTripRepo(None)
    repo_.trips[trip.share_code] = trip
    svc, fake = service()
    places = FakePlaceRepo.from_json(FIXTURES / "validator_places.json")
    assert step_route(TripDeps(trips=repo_, places=places, route=svc), trip.share_code, 3)["available"]
    assert (float(fake.calls[0][1]["start_y"]), float(fake.calls[0][1]["start_x"])) == A


def test_no_key_answers_no_route(client):  # noqa: F811
    client.trips.route = RouteService(None)  # KAKAO_REST_API_KEY 없음
    _, base = at_step2(client)
    r = client.get(f"{base}/steps/2/route")
    assert r.status_code == 200 and r.json()["available"] is False and r.json()["reason"] == "NO_KEY"
    client.trips.route = None  # 서비스 자체가 없을 때도 같다
    assert client.get(f"{base}/steps/2/route").json()["reason"] == "NO_KEY"


# ---------------------------------------------------------------- 서비스
def test_no_cache_calls_every_time():
    """카카오 결과는 저장하지 않는다: 같은 구간도 매번 새로 부른다."""
    svc, fake = service()
    first = svc.find(A, B)
    second = svc.find(A, B)
    assert first is not second and fake.names().count("publictraffic") == 2
    assert svc.calls_today("publictraffic") == 2 and not hasattr(svc, "_cache")


def test_daily_cap_per_api_and_new_day():
    clock = Clock()
    svc, fake = service(clock=clock, kakao_route_daily_cap=2)
    assert svc.find(A, B).available and svc.find(A, B).available
    r = svc.find(A, B)
    assert (r.available, r.reason) == (False, "LIMIT") and fake.names().count("publictraffic") == 2
    # 도보 한도는 따로 센다: 첫 경로의 도보 조각 2건으로 다 씀 → 둘째 경로부터 도보 조각은 직선 추정
    assert svc.calls_today("walk") == 2
    near = (A[0] + 0.004, A[1])
    assert svc.find(A, near).provider == "ESTIMATE"
    clock.now = NOW + timedelta(days=1)  # KST 날짜가 바뀌면 다시 0부터
    assert svc.find(A, near).provider == "KAKAO" and svc.find(A, B).available


def test_short_distance_uses_kakao_walk():
    svc, fake = service()
    near = (A[0] + 0.004, A[1])  # 약 445m (route_walk_only_m 이하)
    r = svc.find(A, near)
    assert (r.available, r.provider, r.fare) == (True, "KAKAO", 0) and fake.names() == ["walk"]
    assert [lg.mode for lg in r.legs] == ["WALK"]
    assert (r.legs[0].distance_m, r.total_minutes) == (646, 10)  # totalDistance 646m, totalTime 578초
    assert r.legs[0].path[0] == A and r.legs[0].path[-1] == near and len(r.legs[0].path) > 2  # 실제 길
    # 키가 없거나 카카오 도보가 안 되면 직선 추정
    assert RouteService(None).find(A, near).provider == "ESTIMATE"
    svc, _ = service(FakeKakao(walk={"status": "START_LINK_NOT_FOUND"}))
    assert svc.find(A, near).provider == "ESTIMATE"


@pytest.mark.parametrize("body,status,reason", [
    ({"status": "NO_RESULTS", "properties": {}}, 200, "NOT_FOUND"),
    ({"status": "ENDNODES_NULL"}, 200, "NOT_FOUND"),
    ({"status": "INVALID_REQUEST"}, 200, "UPSTREAM_ERROR"),
    ({"code": -401, "msg": "ip mismatched!"}, 401, "UPSTREAM_ERROR"),
    ({"code": -3, "msg": "disabled"}, 403, "UPSTREAM_ERROR"),
    ({"code": -10, "msg": "API limit has been exceeded."}, 400, "LIMIT"),
    ({"status": "OK", "routes": []}, 200, "NOT_FOUND"),
])
def test_kakao_errors_become_no_route(body, status, reason, caplog):
    svc, fake = service(FakeKakao(transit=body, status=status))
    with caplog.at_level(logging.INFO):
        r = svc.find(A, B)
    assert (r.available, r.reason, r.provider, r.legs) == (False, reason, "NONE", [])
    assert KEY not in caplog.text


def test_decimal_coords_from_db():
    """DB numeric 좌표(Decimal)가 와도 계산이 된다 (카카오 좌표는 float)."""
    from decimal import Decimal

    svc, _ = service()
    r = svc.find((Decimal("36.366868"), Decimal("127.387019")), (Decimal("36.327685"), Decimal("127.427224")))
    assert r.available and r.legs[0].path[0] == A


def test_timeout_and_equal_points():
    svc, _ = service(FakeKakao(status=httpx.ReadTimeout("slow")))
    assert svc.find(A, B).reason == "UPSTREAM_ERROR"
    svc, fake = service(FakeKakao(transit={"status": "EQUAL_POINTS"}))
    r = svc.find(A, B)
    assert (r.available, r.provider) == (True, "KAKAO") and fake.names() == ["publictraffic", "walk"]


# ---------------------------------------------------------------- 숨김 (serialize_route 한 곳)
def _step(name="성심당 본점", alight="중앙로역 (2번 출구)", seq=2, status="OPEN", lat=B[0], lng=B[1]):
    return StepRecord(seq=seq, place_id=f"p{seq}", status=status, planned_arrive_at=None,
                      planned_leave_at=None, tags=[], missions=[], name=name, category="맛집·카페",
                      lat=lat, lng=lng,
                      alight_stop=alight, kakao_place_url=None)


def _trip(steps, region="부여", current=1):
    return TripRecord(share_code="ABCDEFGH", generation_id="g", plan_index=0, reveal_mode="FULL",
                      trip_date=date(2026, 12, 22), male_count=1, female_count=1, region=region,
                      status="IN_PROGRESS", current_seq=current, leave_last_place_by=NOW, return_alert_at=NOW,
                      steps=steps)


def test_serialize_route_masks_place_words():
    legs = [RawLeg("BUS", 10, 3000, line="성심당순환", board_stop="중앙로역 맞은편", stops=5, path=[A, B]),
            RawLeg("BUS", 5, 1000, line="102", board_stop="대전역", stops=2, path=[A, B])]
    out = serialize_route(_step(), RouteResult(True, "KAKAO", total_minutes=15, fare=1500, legs=legs))
    assert out["legs"][0]["line"] == "○○○순환" and out["legs"][0]["board_stop"] == "○○○역 맞은편"
    assert out["legs"][1]["board_stop"] == "대전역"  # 지역 이름 '대전'은 가리지 않는다
    legs = [RawLeg("BUS", 9, 1, line="1", board_stop="이응노 기념비 앞", stops=1, path=[A, B]),
            RawLeg("BUS", 9, 1, line="1", board_stop="시립미술관", stops=1, path=[A, B])]
    museum = serialize_route(_step("이응노미술관", "시립미술관 정류장"),
                             RouteResult(True, "KAKAO", total_minutes=9, fare=0, legs=legs))
    assert [lg["board_stop"] for lg in museum["legs"]] == ["○○○ 기념비 앞", "○○○○○"]


def test_terminal_is_origin_for_first_step():
    """대전 밖 지역 1번 단계: '가는 편' 도착 터미널 좌표에서 출발 (좌표 파일에 있을 때만)."""
    places = FakePlaceRepo.from_json(FIXTURES / "validator_places.json")
    term = (36.2789, 126.9075)
    step = _step(seq=1)
    trip = _trip([step])
    repo_ = MemoryTripRepo(None)
    repo_.trips[trip.share_code] = trip
    svc, fake = service()
    deps = TripDeps(trips=repo_, places=places, route=svc,
                    terminal_points={"terminal:부여시외버스터미널": term})
    assert step_route(deps, "ABCDEFGH", 1)["available"]
    assert (float(fake.calls[0][1]["start_y"]), float(fake.calls[0][1]["start_x"])) == term
    deps.terminal_points = {}
    assert step_route(deps, "ABCDEFGH", 1)["reason"] == "NO_ORIGIN"



# ---------------------------------------------------------------- 도보 조각 (12/22: 직선 대신 실제 길)
def test_walk_pieces_follow_streets():
    """카카오 대중교통 경로에는 도보 선이 없을 때가 많다. 앞·뒤 도보 조각을 카카오 도보 경로로 바꾼다."""
    svc, fake = service()
    r = svc.find(A, B)
    head, tail = r.legs[0], r.legs[-1]
    assert head.mode == tail.mode == "WALK" and not head.estimated and not tail.estimated
    assert head.path[0] == A and tail.path[-1] == B and len(head.path) > 2 and len(tail.path) > 2
    assert (head.minutes, head.distance_m) == (10, 646)  # 카카오 도보 totalTime·totalDistance
    walk_calls = [p for n, p, _ in fake.calls if n == "walk"]
    assert (float(walk_calls[0]["start_y"]), float(walk_calls[0]["start_x"])) == A  # 출발점 → 첫 정류장
    assert (float(walk_calls[1]["end_y"]), float(walk_calls[1]["end_x"])) == B  # 마지막 정류장 → 장소


def test_walk_piece_falls_back_to_straight_line():
    svc, _ = service(FakeKakao(walk={"status": "START_LINK_NOT_FOUND"}))
    r = svc.find(A, B)
    assert r.available and r.legs[0].estimated and len(r.legs[0].path) == 2  # 도보 경로가 안 되면 직선 추정


def test_walking_step_without_line_joins_neighbours():
    """대중교통 경로 안 도보(갈아타기) 구간에 선이 없으면 앞 구간 끝 → 다음 구간 첫 점으로 잇는다.
    (예전에는 출발점 → 도착점 전체 직선이 그려졌다)"""
    import copy

    body = copy.deepcopy(TRANSIT)
    steps = body["routes"][0]["steps"]
    walking = next(s for s in steps if s["properties"]["type"] == "WALKING")
    walking.pop("path")
    svc, fake = service(FakeKakao(transit=body, walk={"status": "START_LINK_NOT_FOUND"}))
    r = svc.find(A, B)
    mid = next(i for i, lg in enumerate(r.legs) if lg.mode == "WALK" and 0 < i < len(r.legs) - 1)
    assert r.legs[mid].path == [r.legs[mid - 1].path[-1], r.legs[mid + 1].path[0]]
    assert r.legs[mid].path != [A, B]


@pytest.mark.parametrize("names,expected", [
    (["630", "620", "622", "623", "624"], "630·620·622"),  # 많으면 카카오 순서대로 앞의 3개
    (["102", "102", "106"], "102·106"),  # 3개 이하면 그대로 (같은 번호는 한 번)
])
def test_bus_names_are_limited(names, expected):
    """12/22 에뮬레이터: 버스가 19개 온 구간에서 앱 카드의 정류장 이름이 세로로 찌그러졌다."""
    import copy

    body = copy.deepcopy(TRANSIT)
    bus = next(s for s in body["routes"][0]["steps"] if s["properties"]["type"] == "BUS")
    bus["properties"]["vehicles"] = [{"name": n} for n in names]
    svc, _ = service(FakeKakao(transit=body), route_max_bus_names=3)
    legs = svc.find(A, B).legs
    assert next(lg.line for lg in legs if lg.mode == "BUS") == expected
    assert next(lg.line for lg in legs if lg.mode == "SUBWAY") == "1호선"  # 지하철 이름은 그대로
