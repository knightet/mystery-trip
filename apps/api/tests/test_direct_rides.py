"""바로 가는 차와 서울 출발 (12/23): 직행이 있으면 타고, 없으면 대전에서 갈아탄다."""

import json
import sys
from pathlib import Path

import pytest

from app import config
from app.repo import FakePlaceRepo
from app.repo.places import direct_from
from app.services import build_tools
from app.services.base_places import find_base_places
from app.services.generate import _for_ai
from app.transit import build_travel_service
from app.transit.kakao_local import region_of
from app.validator.rides import plan_rides
from tests.test_departure import FakeKakao, service
from tests.test_generate import body, client, plan, repo, walk  # noqa: F401
from tests.test_start_return import BACK, GO, names, request

REPO = Path(__file__).resolve().parents[3]
GJ, BY, DJ = "공주종합버스터미널", "부여시외버스터미널", "대전복합터미널"


def ride(a, b, frm, to, minutes=60, fare=6000, **kw):
    runs = [{"at": f"{h:02d}:00", "min": minutes, "fare": fare, "kind": "일반"} for h in range(7, 22)]
    row = {"from_region": a, "to_region": b, "mode": "시외버스", "from_terminal": frm, "to_terminal": to}
    times = {"first_departure": "07:00", "last_departure": "21:00", "departures": runs}
    return direct_from({**row, **times, "minutes": minutes, "fare": fare, **kw})


@pytest.fixture
def near(repo):  # noqa: F811
    """공주 → 부여만 직행. 서울은 부여와 양쪽 직행, 대전과 열차."""
    direct = [ride("공주", "부여", GJ, BY, 55, 5900),
              ride("서울", "부여", "서울남부터미널", BY, 130, 20400),
              ride("부여", "서울", BY, "서울남부터미널", 150, 20400),
              ride("서울", "대전", "서울역", "대전역", 120, 10800),
              ride("대전", "서울", "대전역", "서울역", 120, 10800)]
    routes = [*repo.transit_routes(), GO, BACK]
    return FakePlaceRepo(repo.places(verified_only=False), repo.holidays(), routes, direct)


def rides(repo, *regions):  # noqa: F811
    return plan_rides(repo.transit_routes, *regions, repo.direct_routes)


# ---------------------------------------------------------------- 어떤 차를 타나
def test_direct_ride_comes_first_and_each_way_is_chosen_alone(near):
    r = rides(near, "공주", "부여", "공주")
    assert names(r.going) == [(GJ, BY)] and r.first is None  # 바로 간다
    assert names(r.returning) == [(BY, "대전서남부터미널"), (DJ, GJ)]  # 오는 직행은 없어 대전에서 갈아탄다
    assert r.complete


def test_daejeon_round_trip_does_not_change(near):
    for region in ("부여", "공주", "대전"):
        assert rides(near, "대전", region, "대전") == plan_rides(near.transit_routes, "대전", region, "대전")


def test_seoul_goes_straight_or_through_daejeon(near):
    r = rides(near, "서울", "부여", "서울")
    assert (names(r.going), names(r.returning)) == ([("서울남부터미널", BY)], [(BY, "서울남부터미널")])
    r = rides(near, "서울", "공주", "서울")
    assert names(r.going) == [("서울역", "대전역"), (DJ, GJ)]
    assert names(r.returning) == [(GJ, DJ), ("대전역", "서울역")] and r.complete
    r = rides(near, "서울", "대전", "부여")
    assert names(r.going) == [("서울역", "대전역")] and names(r.returning) == [("대전서남부터미널", BY)]
    assert not rides(near, "서울", "세종", "서울").complete  # 세종은 걸리는 시간을 모른다


# ---------------------------------------------------------------- 일정·비용·AI
def test_direct_course_is_timed_and_paid(near):
    req = request("서울", start="07:30", end="21:00", budget=60000)
    tools = build_tools(near, req, region="부여", travel=build_travel_service(near, use_env=False))
    check = tools.validate_plan(plan(near, "부여", "x", "국립부여박물관", "구드래돌쌈밥", "궁남지"))
    assert check.passed, check.failures
    moves = [t for t in check.timeline if t.kind == "MOVE"]
    seoul, buyeo = "terminal:서울남부터미널", f"terminal:{BY}"
    assert (moves[0].from_id, moves[0].to_id) == (seoul, buyeo) and moves[-1].to_id == seoul
    assert f"{moves[0].start_at:%H:%M}" == "08:00" and moves[-1].end_at <= req.return_by
    assert not any("대전" in (t.from_id or "") for t in moves)
    assert check.cost.transit >= 2 * 20400
    asked, _ = _for_ai(req, tools)
    assert asked.start_region == "서울"


def test_estimated_fare_is_marked(near):
    near._direct = [ride(r.from_region, r.region, r.from_terminal, r.to_terminal, fare_is_estimate=True)
                    for r in near._direct]
    req = request("서울", start="07:30", end="21:00", budget=60000)
    tools = build_tools(near, req, region="부여", travel=build_travel_service(near, use_env=False))
    check = tools.validate_plan(plan(near, "부여", "x", "국립부여박물관", "구드래돌쌈밥", "궁남지"))
    assert check.passed and check.cost.is_estimate


# ---------------------------------------------------------------- 서울은 출발·도착만
DECLINE = {"공주", "부여", "논산", "금산", "보령", "예산", "옥천", "영동", "제천", "무주", "김제", "정읍",
           "남원", "안동", "밀양", "통영", "단양", "영주", "청도", "서천", "장성", "곡성",
           "구례", "임실", "함안"}  # 행안부 인구감소지역 고시 (2026-10-20 시행)


@pytest.mark.real_regions
def test_courses_are_only_made_in_population_decline_areas():
    """떠나고 돌아오는 곳은 더 많지만 코스는 인구감소지역에서만 만든다 (12/24 이태희 요청)."""
    assert set(config.enabled_regions()) == DECLINE
    assert {"대전", "세종", "청주", "서울"} <= set(config.start_regions()) - DECLINE


def test_every_start_has_a_ride_out_and_back(seed):
    """출발지로만 더한 곳마다 인구감소지역으로 바로 오가는 차가 있어야 한다."""
    pairs = {(r["from_region"], r["to_region"]) for r in seed.load()}
    old = {"대전", "세종", "청주"}  # 대전 ↔ 지역 표(transit_routes)로 다닌다
    for start in set(config.start_regions()) - DECLINE - old:
        out = {b for a, b in pairs if a == start and b in DECLINE}
        assert out & {a for a, b in pairs if b == start}, start


def test_generate_from_seoul(client, near):  # noqa: F811
    client.deps.conn = near
    r = client.post("/api/v1/courses/generate", json=body(start="07:30", end="21:00", budget=60000)
                    | {"start_region": "서울", "end_region": "서울"})
    assert r.status_code == 200, r.text
    cards = r.json()["cards"]
    assert len(cards) == 3 and all(c.get("region") != "서울" for c in cards)
    assert {c["outbound_bus"]["from_terminal"] for c in cards} <= {"서울남부터미널", "서울역"}


@pytest.mark.parametrize("address,region", [
    ("인천 미추홀구 연남로 35", "인천"), ("경기 수원시 팔달구 덕영대로 924", "수원"),
    ("강원특별자치도 원주시 북원로 1860", "원주"), ("경기도 양평군 양평읍 역전길 30", "양평"),
    ("경북 안동시 경동로 1", "안동"), ("경상남도 밀양시 중앙로 62", "밀양"),
    ("경남 통영시 광도면 죽림3로 1", "통영"), ("전남 구례군 구례읍 봉성산길 1", "구례"),
    ("경상북도 영주시 선비로 64", "영주"), ("충북 단양군 단양읍 수변로 1", "단양"),
    ("부산 동구 중앙대로 206", "부산"), ("대구광역시 동구 동대구로 550", "대구"),
    ("광주 북구 무등로 235", "광주"), ("전남 여수시 망양로 2", "여수"), ("전라남도 목포시 영산로 98", "목포"),
    ("전북특별자치도 전주시 덕진구 동부대로 680", "전주"), ("충북 충주시 충원대로 539", "충주"),
    ("경기 광주시 경안로 1", None), ("경남 창원시 의창구 상남로 381", "창원"), ("울산 남구 삼산로 1", None)])
def test_address_all_over_the_country(address, region):
    assert region_of(address, config.start_regions()) == region


@pytest.mark.parametrize("address", ["서울 용산구 한강대로 405", "서울특별시 중구 세종대로 110"])
def test_seoul_address_can_be_chosen(address):
    assert region_of(address, config.start_regions()) == "서울"
    assert region_of(address, config.enabled_regions()) is None
    doc = {"place_name": "어딘가", "address_name": address, "x": "126.97", "y": "37.55"}
    route, _ = service(FakeKakao([doc]))
    assert [p["region"] for p in find_base_places(route, query="어딘가")["places"]] == ["서울"]


# ---------------------------------------------------------------- 시각표 파일
@pytest.fixture
def seed(monkeypatch):
    monkeypatch.syspath_prepend(str(REPO))
    from scripts.ingest import direct_routes

    yield direct_routes
    sys.modules.pop("scripts.ingest.direct_routes", None)


def test_seed_is_whole(seed):
    rows = seed.load()
    pairs = {(r["from_region"], r["to_region"]) for r in rows}
    known = set(config.start_regions())
    assert {x for p in pairs for x in p} <= known
    assert {("서울", "대전"), ("대전", "서울"), ("공주", "부여"), ("부여", "논산"), ("김제", "정읍")} <= pairs
    # 대전 ↔ 코스 지역은 transit_routes에만 있다
    assert not any("대전" in p and set(p) & {*DECLINE, "세종", "청주"} for p in pairs)
    for r in rows:
        c = seed.columns(r)
        assert c["minutes"] > 0 and c["fare"] and c["daily_count"] >= seed.MIN_DAILY
        assert direct_from(c | {"departures": r["departures"]}).from_region == r["from_region"]


def test_seed_rejects_rare_or_untimed_rides(seed, tmp_path):
    row = seed.load()[0]
    for bad in ({"departures": row["departures"][:3]},
                {"departures": [{**d, "min": None} for d in row["departures"]]}):
        f = tmp_path / "d.json"
        f.write_text(json.dumps([row | bad], ensure_ascii=False), encoding="utf-8")
        with pytest.raises(ValueError):
            seed.load(f)
