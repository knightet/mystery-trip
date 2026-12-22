"""list_candidates·운영시간 판단 (가짜 저장소, DB 없이)."""

from datetime import date, datetime

import pytest
from agent_io import Candidate, GenerateRequest

from app.candidates import NoRegionAvailable, choose_region, list_candidates, region_ready
from app.clock import KST
from app.config import rules
from app.opening import HolidayCalendar, day_status
from app.paths import REPO_ROOT
from app.repo import FakePlaceRepo

DEV = REPO_ROOT / "apps" / "api" / "tests" / "fixtures" / "places_dev.json"


@pytest.fixture
def repo():
    return FakePlaceRepo.from_json(DEV)


def req(d: str, budget=30000, seed=1):
    day = date.fromisoformat(d)
    return GenerateRequest(
        male_count=1, female_count=1, budget_per_person=budget, trip_date=day,
        depart_after=datetime(day.year, day.month, day.day, 9, 0, tzinfo=KST),
        return_by=datetime(day.year, day.month, day.day, 21, 0, tzinfo=KST),
        intensity="NORMAL", reveal_mode="PARTIAL", seed=seed,
    )


def names(result):
    return {c.name.removeprefix("가짜 장소 ") for c in result.candidates}


def test_returns_agent_io_candidates(repo, monkeypatch):
    monkeypatch.delenv("DEMO_REGION", raising=False)
    res = list_candidates(req("2026-12-22"), repo)  # 화요일
    assert res.region == "대전"
    assert all(isinstance(c, Candidate) for c in res.candidates)
    assert "M 이용료 모름" not in names(res)  # 이용료 모름 → 뺌
    assert "N 좌표 없음" not in names(res)  # 확인필요 → 후보 아님
    reasons = {e["name"]: e["reason"] for e in res.excluded}
    assert reasons["가짜 장소 M 이용료 모름"] == "이용료 모름"


def test_monday_closures(repo):
    res = list_candidates(req("2026-12-21"), repo, region="대전")  # 월요일
    got = names(res)
    for closed in ["A 박물관", "B 미술관", "F 고택", "H 찻집", "I 국밥집"]:
        assert closed not in got
    assert {"C 공원", "J 빵집", "E 체험장"} <= got


def test_second_fourth_monday_and_holiday(repo):
    cal = HolidayCalendar(repo.holidays())
    g = next(p for p in repo.places() if p.name.endswith("G 전시관"))
    assert not day_status(g, date(2026, 12, 28), cal, rules()).is_open  # 넷째 월요일
    assert day_status(g, date(2026, 12, 21), cal, rules()).is_open  # 셋째 월요일
    assert not day_status(g, date(2026, 12, 25), cal, rules()).is_open  # 성탄절(금)


def test_shift_if_holiday(repo):
    """월요일이 공휴일이면 그날은 열고 다음 날 쉰다 (가짜 공휴일로 확인)."""
    from app.repo import Holiday

    cal = HolidayCalendar([Holiday(date(2027, 1, 4), "가짜 공휴일", "other")])  # 월요일
    a = next(p for p in repo.places() if p.name.endswith("A 박물관"))
    assert day_status(a, date(2027, 1, 4), cal, rules()).is_open
    assert not day_status(a, date(2027, 1, 5), cal, rules()).is_open


def test_holiday_hours_and_break_windows(repo):
    cal = HolidayCalendar(repo.holidays())
    e = next(p for p in repo.places() if p.name.endswith("E 체험장"))
    st = day_status(e, date(2026, 12, 25), cal, rules())  # 금요일이지만 공휴일 → 공휴일 행
    assert st.windows[0].open_at.hour == 12
    i = next(p for p in repo.places() if p.name.endswith("I 국밥집"))
    st = day_status(i, date(2026, 12, 22), cal, rules())
    assert [(w.open_at.hour, w.close_at.hour) for w in st.windows] == [(9, 15), (17, 20)]
    assert st.windows[0].last_entry_at is None  # 브레이크 앞 구간
    assert st.windows[1].last_entry_at.hour == 19  # 닫기 60분 전 (rules.json)


def test_new_year_closed(repo):
    res = list_candidates(req("2027-01-01"), repo, region="대전")
    assert "F 고택" not in names(res)


def test_budget_filter(repo):
    res = list_candidates(req("2026-12-22", budget=10000), repo, region="대전")
    assert "E 체험장" not in names(res)  # 15,000원


def test_region_threshold(repo, monkeypatch):
    monkeypatch.delenv("DEMO_REGION", raising=False)
    assert region_ready(repo.places(region="대전"), rules())
    assert not region_ready(repo.places(region="공주"), rules())
    assert choose_region(repo, seed=7, rules=rules()) == "대전"
    with pytest.raises(NoRegionAvailable):
        choose_region(FakePlaceRepo(), seed=1, rules=rules())


def test_demo_region_env(repo, monkeypatch):
    monkeypatch.setenv("DEMO_REGION", "대전")
    assert choose_region(FakePlaceRepo(), seed=1, rules=rules()) == "대전"
    monkeypatch.setenv("DEMO_REGION", "서울")
    with pytest.raises(NoRegionAvailable):
        choose_region(repo, seed=1, rules=rules())


def test_open_windows_are_kst(repo):
    res = list_candidates(req("2026-12-22"), repo, region="대전")
    a = next(c for c in res.candidates if c.name.endswith("A 박물관"))
    assert a.open_windows[0].open_at.utcoffset().total_seconds() == 9 * 3600
    assert a.open_windows[0].last_entry_at.hour == 17


def test_food_without_fee_counts_as_free():
    from app.candidates import admission_fee
    from app.repo.places import place_from

    base = {"id": "x", "name": "가짜 식당", "region": "대전", "status": "검증완료", "fee_adult": None}
    assert admission_fee(place_from({**base, "categories": ["맛집·카페"]})) == 0
    assert admission_fee(place_from({**base, "categories": ["액티비티"]})) is None


# ---------------------------------------------------------------- 모자 지역 (12/22 기본안 변경)
def test_demo_region_list(repo, monkeypatch):
    from app import config
    from app.candidates import demo_regions, region_order

    monkeypatch.setattr(config, "enabled_regions", lambda: ["대전", "공주", "부여"])
    monkeypatch.setenv("DEMO_REGION", " 대전, 부여·대전 ")
    assert demo_regions() == ["대전", "부여"]
    orders = {tuple(region_order(FakePlaceRepo(), s, rules())) for s in range(30)}
    assert orders == {("대전", "부여"), ("부여", "대전")}  # 정한 지역 안에서만, seed로 순서
    monkeypatch.setenv("DEMO_REGION", "대전,서울")
    with pytest.raises(NoRegionAvailable):
        region_order(repo, seed=1, rules=rules())



def test_region_ready_counts_only_places_with_coords_and_stay(repo):
    """좌표·머무는 시간이 없는 장소는 후보에서 늘 빠지므로 지역 기준 수에도 세지 않는다."""
    from dataclasses import replace

    places = repo.places(region="대전")
    assert region_ready(places, rules())
    n = len(places) - rules()["region_min_verified"] + 1  # 이만큼 좌표를 지우면 기준 미달
    broken = [replace(p, lat=None) if i < n else p for i, p in enumerate(places)]
    assert not region_ready(broken, rules())
    no_stay = [replace(p, stay_min=None) if i < n else p for i, p in enumerate(places)]
    assert not region_ready(no_stay, rules())


def test_demo_region_drops_regions_without_enough_data(repo, monkeypatch):
    """DEMO_REGION 중 데이터가 모자란 지역은 빼고, 모두 모자라면 데모를 위해 그대로 쓴다."""
    from app import config
    from app.candidates import ready_regions

    monkeypatch.setattr(config, "enabled_regions", lambda: ["대전", "공주", "부여"])
    monkeypatch.setenv("DEMO_REGION", "대전,공주")  # 가짜 데이터에는 공주 장소가 없다
    assert ready_regions(repo, rules()) == ["대전"]
    monkeypatch.setenv("DEMO_REGION", "공주,부여")
    assert ready_regions(repo, rules()) == ["공주", "부여"]
    monkeypatch.delenv("DEMO_REGION")
    assert ready_regions(repo, rules()) == ["대전"]

def test_card_regions_three_patterns():
    from app.candidates import ALL_DIFF, ONE_OFF, SAME, card_regions

    regions = ["공주", "대전", "부여", "청주"]
    seen = {}
    for seed in range(60):
        pattern, slots = card_regions(regions, seed)
        assert len(slots) == 3 and set(slots) <= set(regions)
        assert len(set(slots)) == {SAME: 1, ONE_OFF: 2, ALL_DIFF: 3}[pattern]
        assert regions[0] in slots  # 첫 지역(region_order가 seed로 고른 지역)은 늘 들어간다
        assert card_regions(regions, seed) == (pattern, slots)  # 같은 seed → 같은 결과
        seen.setdefault(pattern, set()).add(tuple(slots))
    assert set(seen) == {SAME, ONE_OFF, ALL_DIFF}
    odd = {next(i for i, r in enumerate(s) if s.count(r) == 1) for s in seen[ONE_OFF]}
    assert len(odd) > 1  # 다른 지역 모자가 늘 같은 자리가 아니다

    assert {card_regions(["대전"], s)[0] for s in range(30)} == {SAME}
    assert {card_regions(["대전", "부여"], s)[0] for s in range(30)} == {SAME, ONE_OFF}
    with pytest.raises(NoRegionAvailable):
        card_regions([], 1)


# ---------------------------------------------------------------- 야경 장소 (12/22)
@pytest.mark.parametrize("start,end,intensity,kept", [
    (10, 20, "NORMAL", False),   # 10:00 + 75분 x 3 = 13:45 < 일몰 17:20 → AI가 넣어도 늘 떨어진다
    (9, 21, "HARD", False),
    (14, 20, "NORMAL", True),    # 14:00 + 75분 x 3 = 17:45 → 마지막에 넣을 수 있다 (DEMO-D2 시각)
    (14, 20, "RELAXED", True),
    (14, 17, "NORMAL", False),   # 해 진 뒤 머물면 귀가 시각을 넘는다
])
def test_night_only_place_needs_an_evening(repo, start, end, intensity, kept):
    from dataclasses import replace

    base = req("2026-12-22")
    target = list_candidates(base, repo, region="대전").candidates[0].place_id
    places = [replace(p, time_slots=("해 질 녘", "밤")) if p.id == target else p
              for p in repo.places(verified_only=False)]
    day = base.trip_date
    request = base.model_copy(update={
        "depart_after": datetime(day.year, day.month, day.day, start, tzinfo=KST),
        "return_by": datetime(day.year, day.month, day.day, end, tzinfo=KST), "intensity": intensity})
    res = list_candidates(request, FakePlaceRepo(places, repo.holidays(), []), region="대전")
    assert (target in {c.place_id for c in res.candidates}) is kept
    if not kept:
        assert "해 진 뒤에만" in next(e["reason"] for e in res.excluded if e["place_id"] == target)
