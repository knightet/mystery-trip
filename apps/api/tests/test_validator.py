"""검증 엔진 (B5). 실제 DB·네트워크 없이 돈다.

데이터: tests/fixtures/validator_places.json (12/21 DB에서 뽑은 장소 17곳).

course-validator 스킬 테스트 목록: 월요일 이응노미술관, 동절기 국립세종수목원 16시 뒤, 부여 1인 2만 원,
대전 코스 월요일 통과, 12/25 휴무, 서버 시간대 UTC.
"""

import os
import time
from datetime import date, datetime, timedelta, timezone

import pytest
from agent_io import GenerateRequest, PlanDraft, PlanStop, TravelLeg

from app.clock import KST
from app.config import rules
from app.paths import REPO_ROOT
from app.repo import FakePlaceRepo
from app.validator import TravelUnavailable, ValidationData, load_validation_data, validate

FIX = REPO_ROOT / "apps" / "api" / "tests" / "fixtures" / "validator_places.json"
WALK = 15  # 가짜 이동: 어디든 도보 15분, 0원


@pytest.fixture(scope="module")
def repo():
    return FakePlaceRepo.from_json(FIX)


def pid(repo, prefix):
    return next(p.id for p in repo.places(verified_only=False) if p.name.startswith(prefix))


def walk(from_id, to_id, at):
    return TravelLeg(
        from_id=from_id,
        to_id=to_id,
        mode="도보",
        minutes=WALK,
        distance_m=1000,
        fare=0,
        depart_at=at,
        arrive_at=at + timedelta(minutes=WALK),
        provider="estimate",
        is_estimate=True,
    )


def req(day, start="09:00", end="21:00", budget=30000):
    d = date.fromisoformat(day)
    h1, m1 = map(int, start.split(":"))
    h2, m2 = map(int, end.split(":"))
    return GenerateRequest(
        male_count=1,
        female_count=1,
        budget_per_person=budget,
        trip_date=d,
        depart_after=datetime(d.year, d.month, d.day, h1, m1, tzinfo=KST),
        return_by=datetime(d.year, d.month, d.day, h2, m2, tzinfo=KST),
        intensity="RELAXED",
        reveal_mode="PARTIAL",
        seed=1,
    )


def run(repo, region, stops, request, travel=walk, candidate_ids=None):
    data = load_validation_data(repo, request, region, travel, candidate_ids)
    plan = PlanDraft(
        region=region, title="테스트 코스", stops=[PlanStop(place_id=p, stay_min=s) for p, s in stops]
    )
    return validate(plan, data), data


def rules_of(result):
    return [(f.rule, f.fix_hint) for f in result.failures]


# ------------------------------------------------------------ 통과
def test_daejeon_course_on_monday_passes(repo):
    """D1 대신 검증완료 장소만으로 만든 대전 코스 (D1의 대전 중앙시장이 아직 확인필요)."""
    stops = [(pid(repo, "성심당"), 40), (pid(repo, "보문산"), 150), (pid(repo, "대복식당"), 50)]
    res, _ = run(repo, "대전", stops, req("2026-12-21"))  # 월요일
    assert res.passed, res.failures
    assert [t.kind for t in res.timeline] == ["MOVE", "STAY", "MOVE", "STAY", "MOVE", "STAY", "MOVE"]
    # 지역만 골랐으니 역에서 떠나 역으로 돌아온다 (12/23)
    assert res.timeline[0].from_id == res.timeline[-1].to_id == "terminal:대전역"
    assert res.cost.transit == 0 and res.cost.admission == 0
    assert res.cost.is_estimate  # 대복식당 이용료 모름 → 추정
    assert res.cost.food_estimate == 0  # 안건 6 기본안: 식비 추정은 예산에 넣지 않음


# ------------------------------------------------------------ 1. 휴무
def test_closed_monday(repo):
    lee = pid(repo, "이응노미술관")
    res, _ = run(repo, "대전", [(pid(repo, "성심당"), 40), (lee, 60)], req("2026-12-21"))
    assert rules_of(res) == [("CLOSED", "REPLACE_PLACE")]
    assert res.failures[0].place_id == lee
    assert "이응노미술관" in res.failures[0].message_ko and "휴무" in res.failures[0].message_ko
    ok, _ = run(repo, "대전", [(pid(repo, "성심당"), 40), (lee, 60)], req("2026-12-22"))  # 화요일
    assert ok.passed


def test_christmas_closure(repo):
    lib = pid(repo, "국립세종도서관")
    res, _ = run(repo, "세종", [(pid(repo, "세종호수공원"), 60), (lib, 60)], req("2026-12-25"))
    assert ("CLOSED", "REPLACE_PLACE") in rules_of(res)
    assert any(f.place_id == lib for f in res.failures)


# ------------------------------------------------------------ 2. 운영시간
def test_arboretum_after_last_entry_in_winter(repo):
    arb = pid(repo, "국립세종수목원")
    stops = [(pid(repo, "세종호수공원"), 60), (arb, 90)]
    res, _ = run(repo, "세종", stops, req("2026-12-22", start="15:00", end="23:00"))
    assert rules_of(res) == [("HOURS", "REORDER")]
    assert "16:00" in res.failures[0].message_ko  # 동절기 입장 마감
    ok, _ = run(repo, "세종", stops, req("2026-12-22", start="09:00", end="23:00"))
    assert ok.passed, ok.failures


def test_stay_past_closing(repo):
    res, _ = run(
        repo, "세종", [(pid(repo, "국립세종수목원"), 150)], req("2026-12-22", start="15:05", end="23:00")
    )
    assert rules_of(res) == [("HOURS", "SHORTEN_STAY")]


def test_hours_unknown_is_hours_failure(repo):
    res, _ = run(repo, "대전", [(pid(repo, "소제동"), 60)], req("2026-12-22"))
    assert rules_of(res) == [("HOURS", "REPLACE_PLACE")]


def test_wait_until_open(repo):
    """문 열기 전에 도착하면 기다렸다 들어간다 (실패 아님)."""
    res, _ = run(repo, "대전", [(pid(repo, "이응노미술관"), 60)], req("2026-12-22", start="08:00"))
    assert res.passed
    assert next(t for t in res.timeline if t.kind == "STAY").start_at.hour == 10


# ------------------------------------------------------------ 3. 귀가
def test_return_misses_last_bus_buffer(repo):
    stops = [(pid(repo, "궁남지"), 200)]
    res, _ = run(repo, "부여", stops, req("2026-12-22", start="15:00", end="23:00"))
    assert rules_of(res) == [("RETURN", "DROP_PLACE")]
    assert "20:30" in res.failures[0].message_ko  # 부여 막차, 30분 전 = 20:00


def test_return_passes_and_leave_times(repo):
    stops = [(pid(repo, "궁남지"), 80), (pid(repo, "국립부여박물관"), 60)]
    res, _ = run(repo, "부여", stops, req("2026-12-22"))
    assert res.passed, res.failures
    # 오는 편 소요 시간이 비어 있어 가는 편 87분으로 본다: 21:00 - 87분 = 19:33까지 터미널, 도보 15분 → 19:18
    assert res.leave_last_place_by == datetime(2026, 12, 22, 19, 18, tzinfo=KST)
    assert res.return_alert_at == res.leave_last_place_by - timedelta(
        minutes=rules()["return_alert_lead_min"]
    )
    kinds = [(t.kind, t.mode) for t in res.timeline]
    assert kinds[0] == ("MOVE", "시외버스") and kinds[-1] == ("MOVE", "시외버스")


# ------------------------------------------------------------ 4. 예산
def test_budget_is_held_against_transport_alone(repo):
    stops = [(pid(repo, "백제문화단지"), 120), (pid(repo, "궁남지"), 60)]
    res, _ = run(repo, "부여", stops, req("2026-12-22", budget=19199))
    assert rules_of(res) == [("BUDGET", "REPLACE_PLACE")]
    assert "교통비 19,200원" in res.failures[0].message_ko
    # 입장료 6,000원은 예산에 넣지 않고 따로 알린다 (12/23)
    ok, _ = run(repo, "부여", stops, req("2026-12-22", budget=19200))
    assert ok.passed
    assert ok.cost.transit == 19200 and ok.cost.admission == 6000 and ok.cost.total == 25200


# ------------------------------------------------------------ 5. 이동
def test_travel_unavailable(repo):
    target = pid(repo, "보문산")

    def travel(f, t, at):
        if t == target:
            raise TravelUnavailable("좌표 없음")
        return walk(f, t, at)

    res, _ = run(repo, "대전", [(pid(repo, "성심당"), 40), (target, 60)], req("2026-12-22"), travel=travel)
    assert rules_of(res) == [("TRAVEL", "REPLACE_PLACE")]
    assert res.failures[0].place_id == target


def test_outbound_after_last_bus(repo):
    """세종 BRT 가는 편 막차보다 늦게 출발하면 TRAVEL."""
    data_req = req("2026-12-22", start="23:50", end="23:59")
    res, data = run(repo, "세종", [(pid(repo, "세종호수공원"), 10)], data_req)
    if data.outbound.last_departure_next_day:  # B2(다음 날 00:23)가 골라지면 이 시각은 통과가 맞다
        assert ("TRAVEL", "START_EARLIER") not in rules_of(res)
    else:
        assert ("TRAVEL", "START_EARLIER") in rules_of(res)


# ------------------------------------------------------------ 6. 장소 풀
def test_pool_rules(repo):
    good = pid(repo, "성심당")
    res, _ = run(
        repo,
        "대전",
        [(good, 40), ("없는-id", 30), (pid(repo, "부소산성"), 60), (pid(repo, "궁남지"), 30), (good, 40)],
        req("2026-12-22"),
    )
    assert [f.rule for f in res.failures] == ["POOL"] * 4
    msgs = " / ".join(f.message_ko for f in res.failures)
    assert (
        "후보 목록에 없는" in msgs
        and "검증완료 장소가 아니다" in msgs
        and "부여 장소" in msgs
        and "두 번" in msgs
    )


def test_pool_respects_candidate_list(repo):
    lee, sung = pid(repo, "이응노미술관"), pid(repo, "성심당")
    res, _ = run(repo, "대전", [(sung, 40), (lee, 60)], req("2026-12-22"), candidate_ids={sung})
    assert rules_of(res) == [("POOL", "REPLACE_PLACE")] and res.failures[0].place_id == lee


# ------------------------------------------------------------ 시간대
def test_same_result_when_input_is_utc(repo):
    stops = [(pid(repo, "궁남지"), 80), (pid(repo, "국립부여박물관"), 60)]
    kst = req("2026-12-22")
    utc = kst.model_copy(
        update={
            "depart_after": kst.depart_after.astimezone(timezone.utc),
            "return_by": kst.return_by.astimezone(timezone.utc),
        }
    )
    a, _ = run(repo, "부여", stops, kst)
    b, _ = run(repo, "부여", stops, utc)
    assert a.model_dump() == b.model_dump()


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="Windows에는 time.tzset이 없다 (CI 리눅스에서 돈다)")
def test_same_result_when_server_tz_is_utc(repo, monkeypatch):
    stops = [(pid(repo, "이응노미술관"), 60)]
    before, _ = run(repo, "대전", stops, req("2026-12-21"))
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    try:
        after, _ = run(repo, "대전", stops, req("2026-12-21"))
    finally:
        monkeypatch.delenv("TZ", raising=False)
        time.tzset()
    assert before.model_dump() == after.model_dump()
    assert os.environ.get("TZ") is None


def test_validation_data_is_plain_input(repo):
    """DB 없이 ValidationData를 직접 만들어도 된다 (A 홀드아웃 측정용)."""
    data = ValidationData(
        request=req("2026-12-22"),
        region="대전",
        places={p.id: p for p in repo.places(region="대전")},
        holidays=repo.holidays(),
        travel=walk,
        rules=rules(),
    )
    res = validate(
        PlanDraft(region="대전", title="t", stops=[PlanStop(place_id=pid(repo, "성심당"), stay_min=40)]), data
    )
    assert res.passed


# ------------------------------------------------------------ 2-1. 해 진 뒤에만 (야경, 12/22 임소영 요청)
def night_repo(repo, prefix="보문산", slots=("해 질 녘", "밤")):
    """보문산을 시간대 '해 질 녘·밤'(낮 없음) 장소로 바꾼 저장소.
    실제 데이터에서는 엑스포다리 야경이 이렇다."""
    from dataclasses import replace

    places = [replace(p, time_slots=slots) if p.name.startswith(prefix) else p
              for p in repo.places(verified_only=False)]
    return FakePlaceRepo(places, repo.holidays(), repo.transit_routes())


def test_night_place_in_daytime_fails(repo):
    night = night_repo(repo)
    view = pid(night, "보문산")
    res, _ = run(night, "대전", [(pid(night, "성심당"), 40), (view, 60)], req("2026-12-22", start="14:00"))
    assert rules_of(res) == [("HOURS", "REORDER")]
    f = res.failures[0]
    assert f.place_id == view and "해 진 뒤" in f.message_ko
    assert "17:20" in f.message_ko  # 12월 일몰 (rules.json)


def test_night_place_after_sunset_passes(repo):
    night = night_repo(repo)
    stops = [(pid(night, "성심당"), 40), (pid(night, "보문산"), 60)]
    # 대전역에서 이동 15분 + 성심당 40분 + 이동 15분 → 18:00 도착 (12월 일몰 17:20 뒤)
    res, _ = run(night, "대전", stops, req("2026-12-22", start="16:50"))
    assert res.passed, res.failures
    night_stay = [t for t in res.timeline if t.kind == "STAY"][-1]
    assert night_stay.start_at.hour == 18 and night_stay.start_at.minute == 0


def test_daytime_or_unknown_slots_have_no_sunset_limit(repo):
    for slots in (("낮", "해 질 녘", "밤"), ()):  # 낮이 있거나 시간대 값이 없으면 제한 없음
        night = night_repo(repo, slots=slots)
        res, _ = run(night, "대전", [(pid(night, "보문산"), 60)], req("2026-12-22", start="10:00"))
        assert res.passed, (slots, res.failures)


def test_sunset_follows_month(repo):
    from app.validator.engine import sunset_at

    r = rules()
    assert sunset_at(date(2026, 12, 22), r).strftime("%H:%M") == r["sunset_by_month"]["12"]
    assert sunset_at(date(2027, 2, 1), r).strftime("%H:%M") == r["sunset_by_month"]["2"]
    assert sunset_at(date(2027, 7, 1), r).strftime("%H:%M") == r["sunset_default"]  # 값 없는 달
    assert sunset_at(date(2026, 12, 22), r).tzinfo == KST
