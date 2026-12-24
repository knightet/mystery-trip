"""B11 데모 점검 (scripts/ingest/demo_check.py): 데모 코스, 휴무 표, 확인일, 하차 정류장 메모. DB 없음."""

import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))

from scripts.ingest import demo_check as dc  # noqa: E402
from scripts.ingest import example_courses as ex  # noqa: E402

from app import config  # noqa: E402
from app.opening import HolidayCalendar  # noqa: E402
from app.repo import FakePlaceRepo  # noqa: E402

FIX = REPO / "apps" / "api" / "tests" / "fixtures" / "validator_places.json"


def test_seed_has_demo_d1_d2_in_buyeo():
    demos = {c["demo"]: c for c in dc.demo_courses(ex.load_courses())}
    assert set(demos) == {"D1", "D2"}  # D1 + 검증 장면용 D2
    assert all(c["region"] == "부여" for c in demos.values())  # 12/24 이태희 결정
    assert date.fromisoformat(demos["D1"]["check"]["date"]).isoweekday() == 1  # D1은 월요일에도 통과해야 함
    assert "신동엽문학관" in [s["name"] for s in demos["D2"]["stops"]]


def test_check_dates_and_monday():
    assert dc.check_dates(date(2026, 12, 24)) == [date(2026, 12, 25), date(2026, 12, 31), date(2027, 1, 1)]
    assert dc.check_dates(date(2026, 12, 28)) == [date(2026, 12, 31), date(2027, 1, 1), date(2027, 12, 25)]
    assert dc.next_monday(date(2026, 12, 23)) == date(2026, 12, 28)
    assert dc.next_monday(date(2026, 12, 28)) == date(2026, 12, 28)
    assert dc.next_monday(date(2026, 12, 27)) == date(2026, 12, 28)


def test_stop_notes_and_suggestions():
    src = "시민천문대 정류장(604번) (출처: https://djstar.kr/theme/s007/index/about_04.php)"
    assert dc.stop_issues(src) == ["출처·링크"]
    assert dc.suggest_stop(src) == "시민천문대 정류장(604번)"
    memo = "공주시외버스터미널↔석장리박물관 시내버스 1시간 간격, 약 10분 (노선 번호 확인 필요)"
    assert dc.stop_issues(memo) == ["확인 필요 메모", "노선 번호 없음"]
    assert dc.suggest_stop(memo) is None  # 사람이 조사
    assert dc.stop_issues("대흥동성당 정류장(31·604번, 약 90m)") == []
    assert dc.stop_issues(None) == ["비어 있음"]


def test_mission_notes_count_sources():
    from app.repo import MissionRow

    class P:
        missions = (MissionRow("퀴즈", "몇 호 관사일까? [출처: https://x.kr]", ("1",), True),
                    MissionRow("퀴즈", "확인 전 [출처: https://y.kr]", ("2",), False),  # 앱에 안 나감
                    MissionRow("사진", "간판 앞 인증샷", None, False))

    assert dc.mission_notes(P) == 1


def test_place_rows_marks_monday_closure_and_age():
    repo = FakePlaceRepo.from_json(FIX)
    places = repo.places(verified_only=False)
    cal, rules = HolidayCalendar(repo.holidays()), config.rules()
    # 테스트 장소 묶음에 있는 대전 코스를 데모처럼 넣는다
    d2 = {**next(c for c in ex.load_courses() if c["code"] == "EX-DJ-4"), "demo": "D2"}
    ids = {p.name: p.id for p in places}
    checked = {ids["이응노미술관"]: date(2026, 12, 20), ids["성심당 본점"]: date(2026, 12, 10)}
    days = [date(2026, 12, 23), date(2026, 12, 28)]
    rows = {r["name"]: r for r in dc.place_rows(d2, places, checked, date(2026, 12, 24), days, cal, rules)}
    assert rows["이응노미술관"]["days"] == {date(2026, 12, 23): "엶", date(2026, 12, 28): "쉼"}
    assert rows["이응노미술관"]["fresh"] and not rows["성심당 본점"]["fresh"]  # 14일 전 → 다시 확인
    assert rows["엑스포다리·엑스포시민광장 야경"]["status"] == "장소 풀에 없음"  # 테스트 장소 묶음에 없음
    text = dc.render(list(rows.values()), days, ["- D2 …"], [], date(2026, 12, 24))
    assert "14일 전 ⚠️ 다시 확인" in text and "| D2 | 이응노미술관 |" in text


def test_clean_stops_moves_source_to_note():
    from scripts.ingest.clean_stops import plan_change

    src = "시민천문대 정류장(604번) (출처: https://djstar.kr/theme/s007/index/about_04.php)"
    assert plan_change(src, "좌표 출처: TourAPI") == (
        "시민천문대 정류장(604번)",
        "좌표 출처: TourAPI; 하차 정류장 출처: https://djstar.kr/theme/s007/index/about_04.php")
    assert plan_change(src, None)[1] == "하차 정류장 출처: https://djstar.kr/theme/s007/index/about_04.php"
    assert plan_change("공주시 봉황산1길 1-2. 정류장 확인 필요", None) is None  # 사람이 조사
    assert plan_change("대흥동성당 정류장(31번)", None) is None  # 이미 깨끗함
    assert plan_change(None, None) is None
