"""B9-2 열린 단계 길 안내: 녹화한 ODsay 응답(fixtures)으로. 네트워크·DB 없음.

흐름은 test_trips와 같은 코스 (이응노미술관 → 성심당 본점(하차 '중앙로역') → 상소동).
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
from app.transit.odsay import OdsayClient, RawLeg
from app.transit.route import ATTRIBUTION, RouteResult, RouteService
from tests.test_contracts import openapi, registry  # noqa: F401
from tests.test_trips import client, repo, start, valid  # noqa: F401

FIXTURES = Path(__file__).parent / "fixtures"
SEARCH = json.loads((FIXTURES / "odsay_search_path.json").read_text(encoding="utf-8"))
LANES = json.loads((FIXTURES / "odsay_load_lane.json").read_text(encoding="utf-8"))
NOW = datetime(2026, 12, 22, 10, 0, tzinfo=KST)
KEY = "test-key-not-real"


class FakeOdsay:
    """httpx MockTransport: 주소별 응답. 받은 요청을 기록한다."""

    def __init__(self, search=SEARCH, lanes=LANES, status=200):
        self.search, self.lanes, self.status, self.calls = search, lanes, status, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        self.calls.append((name, dict(request.url.params)))
        if isinstance(self.status, Exception):
            raise self.status
        body = self.search if name == "searchPubTransPathT" else self.lanes
        return httpx.Response(self.status, json=body)

    def names(self):
        return [n for n, _ in self.calls]


class Clock:
    def __init__(self, now=NOW):
        self.now = now

    def __call__(self):
        return self.now


def service(fake=None, clock=None, **rule_overrides):
    fake = fake or FakeOdsay()
    rules = {**config.rules(), **rule_overrides}
    http = httpx.Client(transport=httpx.MockTransport(fake))
    return RouteService(OdsayClient(KEY, 8, http=http), rules=lambda: rules, clock=clock or Clock()), fake


def at_step2(client):  # noqa: F811
    """1단계를 건너뛰어 2단계(성심당 본점)가 OPEN인 상태."""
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
    assert route["available"] and route["provider"] == "ODSAY" and route["attribution"] == ATTRIBUTION
    assert (route["total_minutes"], route["fare"]) == (31, 1500)
    assert [lg["mode"] for lg in route["legs"]] == ["WALK", "BUS", "SUBWAY", "WALK"]  # 0분 환승 도보는 뺌
    bus, sub = route["legs"][1], route["legs"][2]
    assert (bus["line"], bus["board_stop"], bus["stops"], bus["headway_min"]) == ("102", "시립미술관", 3, 9)
    assert (sub["line"], sub["board_stop"], sub["stops"]) == ("대전 1호선", "서대전네거리", 4)
    assert len(sub["path"]) == 4  # loadLane 경로선
    assert route["legs"][0]["path"][0] == [36.366868, 127.387019]  # 출발점 = 직전 장소(이응노미술관)
    assert route["legs"][-1]["path"][-1] == [36.327685, 127.427224]  # 끝 = 열린 장소 좌표
    text = json.dumps(route, ensure_ascii=False)
    # 장소 이름·마지막 하차 정류장('중앙로')·방면·중간 정류장 이름이 응답 어디에도 없다
    for word in ("성심당", "중앙로", "판암", "중구청", "정부청사", "endName", "alight"):
        assert word not in text, word
    # 사용자 위치는 받지 않는다: 길찾기 출발은 직전 장소 좌표
    assert fake.names() == ["searchPubTransPathT", "loadLane"]
    params = fake.calls[0][1]
    assert (float(params["SY"]), float(params["SX"])) == (36.366868, 127.387019)
    assert fake.calls[1][1]["mapObject"] == "0:0@30112:1:12:15@1:2:105:109"
    # 로그에 키·좌표·정류장 이름이 없다
    assert KEY not in caplog.text and "127.38" not in caplog.text and "시립미술관" not in caplog.text
    # 여행 기록에도 경로가 남지 않는다
    assert "시립미술관" not in json.dumps(client.trips.trips.load(code).step(2).__dict__, default=str,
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


def test_no_key_answers_no_route(client):  # noqa: F811
    client.trips.route = RouteService(None)  # ODSAY_API_KEY 없음
    _, base = at_step2(client)
    r = client.get(f"{base}/steps/2/route")
    assert r.status_code == 200 and r.json()["available"] is False and r.json()["reason"] == "NO_KEY"
    client.trips.route = None  # 서비스 자체가 없을 때도 같다
    assert client.get(f"{base}/steps/2/route").json()["reason"] == "NO_KEY"


# ---------------------------------------------------------------- 서비스
A, B = (36.366868, 127.387019), (36.327685, 127.427224)


def test_memory_cache_and_ttl():
    clock = Clock()
    svc, fake = service(clock=clock, route_cache_min=30)
    first = svc.find(A, B)
    assert svc.find(A, B) is first and fake.names() == ["searchPubTransPathT", "loadLane"]  # 캐시
    assert svc.calls_today() == 2
    clock.now = NOW + timedelta(minutes=31)
    svc.find(A, B)
    assert len(fake.calls) == 4  # 30분 지나면 다시 부른다


def test_daily_cap_and_new_day():
    clock = Clock()
    svc, fake = service(clock=clock, odsay_daily_cap=3)
    assert svc.find(A, B).available  # 2건
    other = (36.30, 127.40)
    r = svc.find(A, other)  # 3건째 길찾기는 되고 경로선은 한도라 정류장 좌표로
    assert r.available and len(fake.calls) == 3 and len(r.legs[1].path) == 4
    r = svc.find(B, other)
    assert (r.available, r.reason) == (False, "LIMIT") and len(fake.calls) == 3
    clock.now = NOW + timedelta(days=1)  # KST 날짜가 바뀌면 다시 0부터
    assert svc.find(B, other).available


def test_walk_only_under_700m_does_not_call():
    svc, fake = service()
    near = (A[0] + 0.004, A[1])  # 약 445m
    r = svc.find(A, near)
    assert (r.available, r.provider, r.fare) == (True, "ESTIMATE", 0) and fake.calls == []
    assert [lg.mode for lg in r.legs] == ["WALK"] and r.legs[0].path == [A, near]
    assert RouteService(None).find(A, near).provider == "ESTIMATE"  # 키가 없어도 된다


@pytest.mark.parametrize("body,status,reason", [
    ({"error": {"code": "-99", "msg": "검색결과가 없습니다."}}, 200, "NOT_FOUND"),
    ({"error": [{"code": "6", "message": "서비스 지역이 아닙니다."}]}, 200, "NOT_FOUND"),
    ({"error": [{"code": "500", "message": "[ApiKeyAuthFailed]"}]}, 200, "UPSTREAM_ERROR"),
    ({}, 500, "UPSTREAM_ERROR"),
    ({"result": {"weird": 1}}, 200, "NOT_FOUND"),
])
def test_odsay_errors_become_no_route(body, status, reason, caplog):
    svc, fake = service(FakeOdsay(search=body, status=status))
    with caplog.at_level(logging.INFO):
        r = svc.find(A, B)
    assert (r.available, r.reason, r.provider, r.legs) == (False, reason, "NONE", [])
    assert KEY not in caplog.text


def test_timeout_and_too_close():
    svc, _ = service(FakeOdsay(status=httpx.ReadTimeout("slow")))
    assert svc.find(A, B).reason == "UPSTREAM_ERROR"
    svc, _ = service(FakeOdsay(search={"error": {"code": "-98", "msg": "출, 도착지가 700m이내입니다."}}))
    r = svc.find(A, B)
    assert (r.available, r.provider) == (True, "ESTIMATE")


def test_lane_failure_keeps_stop_points():
    svc, fake = service(FakeOdsay(lanes={"error": [{"code": "-8", "message": "x"}]}))
    r = svc.find(A, B)
    assert r.available and fake.names() == ["searchPubTransPathT", "loadLane"]
    assert len(r.legs[1].path) == 4 and len(r.legs[2].path) == 3  # 정류장 좌표 그대로


# ---------------------------------------------------------------- 숨김 (serialize_route 한 곳)
def _step(name="성심당 본점", alight="중앙로역 (2번 출구)"):
    return StepRecord(seq=2, place_id="p", status="OPEN", planned_arrive_at=None, planned_leave_at=None,
                      tags=[], missions=[], name=name, category="맛집·카페", lat=B[0], lng=B[1],
                      alight_stop=alight, kakao_place_url=None)


def test_serialize_route_masks_place_words():
    legs = [RawLeg("BUS", 10, 3000, line="성심당순환", board_stop="중앙로역 맞은편", stops=5, path=[A, B]),
            RawLeg("BUS", 5, 1000, line="102", board_stop="대전역", stops=2, path=[A, B])]
    out = serialize_route(_step(), RouteResult(True, "ODSAY", total_minutes=15, fare=1500, legs=legs))
    assert out["legs"][0]["line"] == "○○○순환" and out["legs"][0]["board_stop"] == "○○○역 맞은편"
    assert out["legs"][1]["board_stop"] == "대전역"  # 지역 이름 '대전'은 가리지 않는다
    legs = [RawLeg("BUS", 9, 1, line="1", board_stop="이응노 기념비 앞", stops=1, path=[A, B]),
            RawLeg("BUS", 9, 1, line="1", board_stop="시립미술관", stops=1, path=[A, B])]
    museum = serialize_route(_step("이응노미술관", "시립미술관 정류장"),
                             RouteResult(True, "ODSAY", total_minutes=9, fare=0, legs=legs))
    assert [lg["board_stop"] for lg in museum["legs"]] == ["○○○ 기념비 앞", "○○○○○"]


def test_terminal_is_origin_for_first_step():
    """대전 밖 지역 1번 단계: '가는 편' 도착 터미널 좌표에서 출발 (좌표 파일에 있을 때만)."""
    places = FakePlaceRepo.from_json(Path(__file__).parent / "fixtures" / "validator_places.json")
    term = (36.2789, 126.9075)
    step = _step()
    step.seq = 1
    trip = TripRecord(share_code="ABCDEFGH", generation_id="g", plan_index=0, reveal_mode="FULL",
                      trip_date=date(2026, 12, 22), male_count=1, female_count=1, region="부여",
                      status="IN_PROGRESS", current_seq=1, leave_last_place_by=NOW, return_alert_at=NOW,
                      steps=[step])
    repo_ = MemoryTripRepo(None)
    repo_.trips[trip.share_code] = trip
    svc, fake = service()
    deps = TripDeps(trips=repo_, places=places, route=svc,
                    terminal_points={"terminal:부여시외버스터미널": term})
    assert step_route(deps, "ABCDEFGH", 1)["available"]
    assert (float(fake.calls[0][1]["SY"]), float(fake.calls[0][1]["SX"])) == term
    deps.terminal_points = {}
    assert step_route(deps, "ABCDEFGH", 1)["reason"] == "NO_ORIGIN"
