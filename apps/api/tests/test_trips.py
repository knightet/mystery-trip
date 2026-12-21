"""B9 여행 진행: 만들기 → 조회 → 도착 → 미션·건너뛰기 → 앞당기기 → 요약, 숨김 규칙. 네트워크·DB 없음.

데이터: tests/fixtures/validator_places.json (test_generate와 같음) + 태그·미션 재료를 여기서 붙인다.
코스는 POST /courses/generate(가짜 파이프라인)로 만들고 같은 메모리 기록에서 여행을 만든다.
"""

import json
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from agent_io import PlanResult, StepTagsMissions
from fastapi.testclient import TestClient

from app.clock import KST
from app.main import app
from app.repo import FakePlaceRepo, MissionRow
from app.repo.examples import FakeExampleRepo
from app.repo.trips import MemoryTripRepo
from app.routes import get_generate_deps, get_trip_deps
from app.services import step_content
from app.services.generate import GenerateDeps, MemoryGenerationStore
from app.services.trips import TripDeps, is_correct
from tests.test_contracts import component_validator
from tests.test_generate import FIX, body, good_plans, registry, walk  # noqa: F401  (registry는 fixture)

NOON = datetime(2026, 12, 22, 10, 0, tzinfo=KST)  # test_generate DAY(화) 10:00


def quiz(prompt, answers, verified=True):
    return MissionRow("퀴즈", prompt, tuple(answers), verified)


@pytest.fixture(scope="module")
def repo():
    """첫 코스(이응노 → 성심당 → 상소동)에 태그·미션 재료를 붙인다."""
    base = FakePlaceRepo.from_json(FIX)
    extra = {
        "이응노": dict(sub_tags=("미술관", "대전 원도심", "추상화"),  # 지역 이름이 든 태그는 빠져야 함
                     missions=(quiz("화가의 호는?", ["고암(顧菴)"]), quiz("확인 전 퀴즈", ["x"], False)),
                     nearest_stop="시립미술관 정류장", kakao_place_url="http://place.map.kakao.com/1"),
        "성심당": dict(sub_tags=("빵집·디저트", "노포"),
                     missions=(MissionRow("사진", "대표 빵 인증샷", None, False),), nearest_stop="중앙로역"),
        "상소동": dict(missions=(quiz("확인 전 퀴즈", ["y"], False),)),  # sub_tags 없음 → 카테고리 이름
    }
    places = []
    for p in base.places(verified_only=False):
        p = replace(p, fee_adult=0) if p.fee_adult is None else p
        for prefix, kw in extra.items():
            if p.name.startswith(prefix):
                p = replace(p, **kw)
        places.append(p)
    return FakePlaceRepo(places, base.holidays(), base.transit_routes())


@pytest.fixture
def client(repo, monkeypatch):
    monkeypatch.setenv("DEMO_REGION", "대전")
    monkeypatch.setattr("app.services.trips.now_kst", lambda: NOON)
    store = MemoryGenerationStore()
    plans = good_plans(repo)
    gen = GenerateDeps(conn=repo, examples=FakeExampleRepo(), store=store, pipeline_name="fake", travel=walk,
                       pipeline=lambda req, tools: PlanResult(
                           ok=True, plans=plans, checks=[tools.validate_plan(p) for p in plans], attempts=1))
    trips = TripDeps(trips=MemoryTripRepo(store), places=repo, tags_fn=None)
    app.dependency_overrides[get_generate_deps] = lambda: gen
    app.dependency_overrides[get_trip_deps] = lambda: trips
    c = TestClient(app)
    c.trips = trips
    c.now = monkeypatch
    yield c
    app.dependency_overrides.clear()


def start(client, mode="PARTIAL"):  # 기본은 이름을 숨기는 방식 (FULL은 B9-3로 여행 중 이름이 보임)
    g = client.post("/api/v1/courses/generate", json=body(mode))
    assert g.status_code == 200, g.text
    r = client.post("/api/v1/trips", json={"generation_id": g.json()["generation_id"], "plan_index": 0,
                                           "reveal_mode": mode})
    assert r.status_code == 200, r.text
    return r.json()


def valid(registry, name, data):  # noqa: F811
    v = component_validator(registry, name)
    assert v.is_valid(data), [e.message for e in v.iter_errors(data)][:3]


NAMES = ("이응노", "성심당", "상소동", "시립미술관", "중앙로역", "kakao")


# ---------------------------------------------------------------- 만들기·숨김
@pytest.mark.parametrize("mode", ["PARTIAL", "RANDOM"])  # FULL은 test_full_name.py
def test_create_trip_hides_locked_and_open_steps(client, registry, mode):  # noqa: F811
    data = start(client, mode)
    valid(registry, "TripCreateResponse", data)
    trip = data["trip"]
    assert len(data["share_code"]) == 8 and trip["share_code"] == data["share_code"]
    assert trip["status"] == "IN_PROGRESS" and trip["current_seq"] == 1 and trip["stamps"] == 0
    assert trip["region"] == "대전" and trip["reveal_mode"] == mode
    first, *rest = trip["steps"]
    assert first["status"] == "OPEN" and first["tags"]
    # 안건 3 ② + B9-2 ②'
    assert set(first) == {"seq", "status", "tags", "planned_arrive_at", "lat", "lng", "bus_numbers", "move"}
    assert first["move"] is None  # 대전 시내 첫 단계는 앞 이동 구간이 없다
    assert first["bus_numbers"] == []  # "시립미술관 정류장"에는 번호가 없다
    assert first["lat"] is not None
    assert first["tags"] == ["미술관", "추상화"]  # '대전 원도심'은 지역 이름이라 빠짐
    assert all(s == {"seq": s["seq"], "status": "LOCKED"} for s in rest)
    text = json.dumps(data, ensure_ascii=False)
    assert not any(n in text for n in NAMES) and "accepted_answers" not in text and "고암" not in text
    assert client.get(f"/api/v1/trips/{data['share_code']}").json() == trip


def test_template_tags_and_missions(client):
    trip = client.trips.trips.load(start(client)["share_code"])
    s1, s2, s3 = trip.steps
    assert [m["type"] for m in s1.missions] == ["퀴즈"]  # 확인된 퀴즈만 (확인 전 퀴즈는 안 씀)
    assert s1.missions[0]["accepted_answers"] == ["고암(顧菴)"]
    assert s2.tags == ["빵집·디저트", "노포"] and [m["type"] for m in s2.missions] == ["사진"]
    assert s3.tags == list(client.trips.places.place(s3.place_id).categories)  # sub_tags 없음 → 카테고리
    assert [m["type"] for m in s3.missions] == ["기록"]  # 쓸 미션이 없으면 기록 미션
    assert all(s.planned_arrive_at is not None for s in trip.steps)


def test_create_errors(client, registry):  # noqa: F811
    gid = client.post("/api/v1/courses/generate", json=body("FULL")).json()["generation_id"]
    missing = "6f1d2c3a-0000-4000-8000-000000000001"
    cases = [({"generation_id": missing, "plan_index": 0, "reveal_mode": "FULL"}, 404,
              "GENERATION_NOT_FOUND"),
             ({"generation_id": gid, "plan_index": 0, "reveal_mode": "RANDOM"}, 422, "REVEAL_MODE_MISMATCH"),
             ({"generation_id": gid, "plan_index": 3, "reveal_mode": "FULL"}, 422, "VALIDATION_ERROR"),
             ({"generation_id": "nope", "plan_index": 0, "reveal_mode": "FULL"}, 422, "VALIDATION_ERROR")]
    for req, status, code in cases:
        r = client.post("/api/v1/trips", json=req)
        assert (r.status_code, r.json()["code"]) == (status, code), r.text
        valid(registry, "Error", r.json())
    assert client.get("/api/v1/trips/ZZZZZZZZ").json()["code"] == "TRIP_NOT_FOUND"


# ---------------------------------------------------------------- 진행 흐름
def test_full_flow_arrive_mission_skip_advance_summary(client, registry):  # noqa: F811
    code = start(client)["share_code"]
    base = f"/api/v1/trips/{code}"

    assert client.post(f"{base}/steps/2/arrive").json()["code"] == "STEP_LOCKED"
    assert client.post(f"{base}/steps/9/arrive").json()["code"] == "STEP_NOT_FOUND"

    r = client.post(f"{base}/steps/1/arrive")  # 본문 없음 = BUTTON
    assert r.status_code == 200, r.text
    valid(registry, "ArriveResponse", r.json())
    step = r.json()["step"]
    assert step["status"] == "ARRIVED" and step["name"] == "이응노미술관"
    assert step["alight_stop"] == "시립미술관 정류장" and step["kakao_place_url"].endswith("/1")
    assert step["arrived_at"].endswith("+09:00") and "accepted_answers" not in json.dumps(step)
    assert client.post(f"{base}/steps/1/arrive").json()["step"] == step  # 다시 보내도 같음

    mid = step["missions"][0]["mission_id"]
    r = client.post(f"{base}/steps/1/mission", json={"mission_id": mid, "action": "ANSWER",
                                                       "answer": " 고 암 "})
    assert r.status_code == 200, r.text
    valid(registry, "MissionResponse", r.json())
    m = r.json()
    assert (m["result"], m["stamp"], m["step"]["status"]) == ("PASSED", True, "DONE")
    assert m["next_step"]["seq"] == 2 and m["next_step"]["status"] == "OPEN" and "name" not in m["next_step"]
    again = client.post(f"{base}/steps/1/mission", json={"mission_id": mid, "action": "SKIP"})
    assert (again.status_code, again.json()["code"]) == (409, "STEP_ALREADY_DONE")

    trip = client.get(base).json()
    assert trip["stamps"] == 1 and trip["current_seq"] == 2 and trip["steps"][2]["status"] == "LOCKED"
    valid(registry, "TripPublic", trip)

    # 2단계: 좌표 도착 (반경 밖 → 409, 안 → 열림). 위치는 저장하지 않는다
    s2 = client.trips.trips.load(code).step(2)

    def geo(dlat):
        where = {"method": "GEO", "lat": s2.lat + dlat, "lng": s2.lng}
        return client.post(f"{base}/steps/2/arrive", json=where)

    far = geo(0.01)
    assert (far.status_code, far.json()["code"]) == (409, "TOO_FAR")
    near = geo(0.0003)  # 약 33m
    assert near.status_code == 200 and near.json()["step"]["name"] == "성심당 본점"
    assert client.trips.trips.load(code).step(2).arrive_method == "GEO"
    photo = near.json()["step"]["missions"][0]["mission_id"]
    r = client.post(f"{base}/steps/2/mission", json={"mission_id": photo, "action": "DONE"})
    assert (r.status_code, r.json()["code"]) == (422, "PHOTO_REQUIRED")  # 사진 없이 DONE
    r = client.post(f"{base}/steps/2/mission", json={"mission_id": photo, "action": "SKIP"})
    m = r.json()
    assert (m["result"], m["stamp"], m["step"]["status"]) == ("SKIPPED", False, "SKIPPED")
    valid(registry, "MissionResponse", r.json())

    assert client.get(f"{base}/summary").json()["code"] == "SUMMARY_NOT_READY"

    # 3단계: 도착 없이 앞당기기 → SKIPPED, arrived_at null, 여행 끝
    r = client.post(f"{base}/advance")
    assert r.status_code == 200, r.text
    valid(registry, "TripPublic", r.json())
    last = r.json()["steps"][2]
    assert r.json()["status"] == "FINISHED" and last["status"] == "SKIPPED" and last["arrived_at"] is None
    assert client.post(f"{base}/advance").json()["code"] == "TRIP_FINISHED"

    s = client.get(f"{base}/summary")
    assert s.status_code == 200, s.text
    valid(registry, "TripSummary", s.json())
    assert [x["name"] for x in s.json()["steps"]] == ["이응노미술관", "성심당 본점", "상소동 산림욕장"]
    assert s.json()["stamps"] == 1


def test_wrong_quiz_answer_fails_without_stamp(client):
    code = start(client)["share_code"]
    mid = client.post(f"/api/v1/trips/{code}/steps/1/arrive").json()["step"]["missions"][0]["mission_id"]
    r = client.post(f"/api/v1/trips/{code}/steps/1/mission",
                    json={"mission_id": mid, "action": "ANSWER", "answer": "모름"}).json()
    assert (r["result"], r["stamp"], r["step"]["status"]) == ("FAILED", False, "DONE")
    assert "고암" in r["explanation"] and r["next_step"]["seq"] == 2


def test_mission_before_arrive_and_unknown_mission(client):
    code = start(client)["share_code"]
    base = f"/api/v1/trips/{code}/steps/1"
    any_id = "00000000-0000-4000-8000-000000000202"
    assert client.post(f"{base}/mission", json={"mission_id": any_id, "action": "SKIP"}).json()["code"] \
        == "STEP_LOCKED"
    client.post(f"{base}/arrive", json={"method": "BUTTON"})
    r = client.post(f"{base}/mission", json={"mission_id": any_id, "action": "SKIP"})
    assert (r.status_code, r.json()["code"]) == (404, "MISSION_NOT_FOUND")


def test_summary_opens_after_leave_time(client):
    data = start(client)
    late = datetime.fromisoformat(data["trip"]["leave_last_place_by"]) + timedelta(minutes=1)
    client.now.setattr("app.services.trips.now_kst", lambda: late)
    r = client.get(f"/api/v1/trips/{data['share_code']}/summary")
    assert r.status_code == 200 and r.json()["status"] == "IN_PROGRESS"


def test_advance_pulls_remaining_times_earlier(client):
    code = start(client)["share_code"]
    before = client.trips.trips.load(code)
    planned = [s.planned_arrive_at for s in before.steps]
    early = before.step(1).planned_leave_at - NOON
    assert early > timedelta(0)
    r = client.post(f"/api/v1/trips/{code}/advance").json()
    assert r["current_seq"] == 2
    assert [s["status"] for s in r["steps"]] == ["SKIPPED", "OPEN", "LOCKED"]
    after = client.trips.trips.load(code)
    assert [s.planned_arrive_at for s in after.steps[1:]] == [p - early for p in planned[1:]]


# ---------------------------------------------------------------- A6 연결 · 정답 비교
def test_agent_tags_used_and_name_filtered(repo):
    places = [p for p in repo.places(verified_only=False) if p.name.startswith(("이응노", "성심당"))]

    def fake_a6(steps, party, lang):
        assert party == 2 and lang == "ko" and steps[0].missions  # StepMaterial로 넘어옴
        return [StepTagsMissions(seq=1, tags=["이응노미술관 가기", "추상화"], missions=[]),
                {"seq": 2, "tags": ["성심당"], "missions": [
                    {"mission_id": "m1", "type": "찾기", "prompt": "빵 찾기", "skippable": True}]}]

    out = step_content.build_step_content(places, 2, "ko", fake_a6)
    assert out[0][0] == ["추상화"] and out[0][1][0]["type"] == "퀴즈"  # 미션이 비면 템플릿
    assert out[1][0] == ["빵집·디저트", "노포"]  # 이름이 든 태그만 있으면 템플릿 태그
    assert out[1][1][0]["type"] == "찾기" and out[1][1][0]["mission_id"] != "m1"  # uuid로 바꿈


def test_agent_timeout_or_error_falls_back(repo):
    places = [p for p in repo.places(verified_only=False) if p.name.startswith("성심당")]

    def slow(*_):
        import time
        time.sleep(1)

    def boom(*_):
        raise RuntimeError("x")

    for fn in (slow, boom):
        out = step_content.build_step_content(places, 1, "ko", fn, timeout=0.05)
        assert out[0][0] == ["빵집·디저트", "노포"]


def test_answer_compare_ignores_space_case_and_variants():
    assert is_correct(" 고 암", ["고암(顧菴)"]) and is_correct("顧菴", ["고암(顧菴)"])
    assert is_correct("1937", ["1937년"]) and is_correct("무령왕", ["사마왕, 무령왕"])
    assert is_correct("ABC", ["abc"]) and not is_correct("", ["abc"]) and not is_correct("고", ["고암"])


# ---------------------------------------------------------------- 출발·이동·귀가 안내 (계약 PR #54, #60)
def _region_check(start, end):
    """부여 코스 검증 결과: 대전 → 부여 첫 차, 터미널 → 장소 A, A → B, B → 터미널, 귀가 차."""
    from agent_io import ValidationResult

    def move(a, b, mode, t0, minutes, est=True):
        return {"kind": "MOVE", "from_id": a, "to_id": b, "mode": mode, "start_at": t0.isoformat(),
                "end_at": (t0 + timedelta(minutes=minutes)).isoformat(), "is_estimate": est}

    def stay(pid, t0, minutes):
        return {"kind": "STAY", "place_id": pid, "start_at": t0.isoformat(),
                "end_at": (t0 + timedelta(minutes=minutes)).isoformat(), "is_estimate": False}

    dj, by = "terminal:대전서남부터미널", "terminal:부여시외버스터미널"
    t0 = datetime(2026, 12, 22, 9, 30, tzinfo=KST)
    return ValidationResult.model_validate({
        "passed": True, "failures": [], "leave_last_place_by": end.isoformat(),
        "return_alert_at": (end - timedelta(minutes=30)).isoformat(),
        "cost": {"transit": 19200, "admission": 0, "food_estimate": 0, "total": 19200, "is_estimate": True},
        "timeline": [
            move(dj, by, "시외버스", t0, 87, est=False),
            move(by, "A", "시내버스", t0 + timedelta(minutes=97), 20),
            stay("A", t0 + timedelta(minutes=117), 60),
            move("A", "B", "도보", t0 + timedelta(minutes=177), 12),
            stay("B", t0 + timedelta(minutes=189), 60),
            move("B", by, "시내버스", start - timedelta(minutes=20), 20),
            move(by, dj, "시외버스", start, 87),
        ]})


def _region_trip(status_b="LOCKED"):
    from datetime import date

    from app.repo.trips import StepRecord, TripRecord

    end = datetime(2026, 12, 22, 17, 13, tzinfo=KST)
    base = dict(planned_arrive_at=end - timedelta(hours=4), planned_leave_at=None, tags=["산책"], missions=[],
                category="자연", kakao_place_url=None)
    steps = [StepRecord(seq=1, place_id="A", status="DONE", name="장소가", lat=36.28, lng=126.91,
                        alight_stop=None, **base),
             StepRecord(seq=2, place_id="B", status=status_b, name="장소나", lat=36.27, lng=126.92,
                        alight_stop="부소산성 정류장 (101·125번)", **base)]
    return TripRecord(share_code="ABCDEFGH", generation_id="g", plan_index=0, reveal_mode="FULL",
                      trip_date=date(2026, 12, 22), male_count=1, female_count=1, region="부여",
                      status="IN_PROGRESS", current_seq=2, leave_last_place_by=end,
                      return_alert_at=end - timedelta(minutes=30), steps=steps)


def test_trip_guide_for_region_trip(repo, registry):  # noqa: F811
    """첫 차·귀가 차는 카드와 같은 차, 열린 단계는 앞 장소에서 무엇을 타고 몇 분.

    목적지 이름·정류장은 없다.
    """
    from types import SimpleNamespace

    from app.services.trips import serialize_trip, trip_guide
    from app.validator.loader import IN, OUT, pick_route

    day = datetime(2026, 12, 22, tzinfo=KST)
    check = _region_check(day.replace(hour=15, minute=50), day.replace(hour=17, minute=13))
    gen = {"checks": [check.model_dump(mode="json")]}
    deps = TripDeps(trips=SimpleNamespace(generation=lambda gid: gen), places=repo)
    trip = _region_trip("OPEN")
    g = trip_guide(deps, trip)
    out, inb = pick_route(repo.transit_routes("부여"), OUT), pick_route(repo.transit_routes("부여"), IN)
    assert g.outbound_bus == {"mode": "시외버스", "from_terminal": "대전서남부터미널",
                              "to_terminal": "부여시외버스터미널", "depart_at": "2026-12-22T09:30:00+09:00",
                              "arrive_at": "2026-12-22T10:57:00+09:00", "fare": out.fare or 0}
    assert g.return_bus == {"mode": "시외버스", "from_terminal": "부여시외버스터미널",
                            "to_terminal": "대전서남부터미널",
                            "planned_depart_at": "2026-12-22T15:50:00+09:00", "fare": inb.fare}
    assert g.moves == {
        "A": {"from_label": "부여시외버스터미널", "mode": "시내버스", "minutes": 20, "is_estimate": True},
        "B": {"from_label": "장소가", "mode": "도보", "minutes": 12, "is_estimate": True},
    }

    data = serialize_trip(trip, g)
    valid(registry, "TripPublic", data)
    opened = data["steps"][1]
    assert opened["move"] == g.moves["B"]
    assert opened["bus_numbers"] == ["101", "125"]
    assert "장소나" not in json.dumps(opened, ensure_ascii=False)  # 목적지 이름은 없다
    assert "move" not in data["steps"][0]  # 도착한 단계엔 이동 안내 없음
    assert serialize_trip(_region_trip("LOCKED"), g)["steps"][1] == {"seq": 2, "status": "LOCKED"}

    other = SimpleNamespace(**{**vars(trip), "plan_index": 2})
    assert trip_guide(deps, other) == type(g)()  # 기록에 없는 코스 → 빈 안내

    def broken(gid):
        raise RuntimeError("db down")

    broken_deps = TripDeps(trips=SimpleNamespace(generation=broken), places=repo)
    assert trip_guide(broken_deps, trip) == type(g)()


def test_daejeon_trip_has_null_buses(client, registry):  # noqa: F811
    data = start(client)
    trip = data["trip"]
    assert trip["outbound_bus"] is None and trip["return_bus"] is None
    r = client.get(f"/api/v1/trips/{data['share_code']}")
    assert r.status_code == 200 and r.json()["return_bus"] is None and r.json()["outbound_bus"] is None
    valid(registry, "TripPublic", r.json())
