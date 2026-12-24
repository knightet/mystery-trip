"""notion_import의 바꾸기 규칙 (DB·네트워크 없이)."""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))

from scripts.ingest.notion_import import (  # noqa: E402
    build,
    build_transit,
    load_config_names,
    mission_rows,
    parse_coords,
)

REGIONS = ["대전", "공주", "세종", "부여", "청주"]
CATS = ["역사·유산", "전시·예술", "자연·풍경", "쉼·힐링", "액티비티", "맛집·카페"]


def place(**kw):
    base = {"u": "u1", "name": "테스트 장소", "r": "대전", "st": "검증 완료", "hid": "2 덜 알려짐",
            "ind": "__NO__", "loc": "__YES__", "stay": 60, "fee": 0, "xy": None, "stop": None,
            "hours": "10:00~18:00", "last": None, "off": None, "hint": "벽돌, 철길", "mis": None, "ans": None,
            "conf": "TourAPI", "src": "https://example.org", "chk": "2026-12-17"}
    return {**base, **kw}


def theme(cats, url="u1"):
    import json

    return {"pool": json.dumps([url]), "r": "대전", "name": "x", "cats": json.dumps(cats, ensure_ascii=False),
            "tags": None, "comp": None, "act": "2 보통", "slots": None, "wx": "__NO__", "rsv": "불필요"}


def test_config_has_six_enabled_categories():
    assert load_config_names("categories.json") == CATS
    # 코스를 만들지 않는 대전·세종·청주도 장소와 교통편은 계속 넣는다 (갈아타기, 이미 만든 여행)
    assert {*REGIONS, "논산", "금산", "옥천", "영동", "무주", "김제", "보령", "예산", "정읍", "남원",
            "밀양", "제천", "안동", "통영", "단양", "함안"} <= set(load_config_names("regions.json"))


def test_verified_without_coords_is_downgraded():
    recs, _, _ = build([place()], [theme(["역사·유산"])], REGIONS, CATS)
    p = recs[0]["place"]
    assert p["notion_status"] == "검증완료"
    assert p["status"] == "확인필요"


def test_verified_with_coords_stays_verified():
    recs, _, _ = build([place(xy="36.3321, 127.4342")], [theme(["역사·유산"])], REGIONS, CATS)
    p = recs[0]["place"]
    assert (p["status"], p["lat"], p["lng"], p["coord_source"]) == ("검증완료", 36.3321, 127.4342, "manual")


def test_swapped_coords_rejected():
    assert parse_coords("127.4342, 36.3321") is None


def test_three_categories_cut_to_two():
    recs, _, cuts = build([place()], [theme(["역사·유산", "자연·풍경", "맛집·카페"])], REGIONS, CATS)
    assert recs[0]["place"]["categories"] == ["역사·유산", "자연·풍경"]
    assert cuts[0]["cut"] == "맛집·카페"


def test_place_without_theme_skipped_and_reported():
    recs, fails, _ = build([place()], [], REGIONS, CATS)
    assert recs == []
    assert fails[0]["column"] == "카테고리"


def test_other_region_skipped():
    recs, _, _ = build([place(r="서울")], [theme(["역사·유산"])], REGIONS, CATS)
    assert recs == []


def test_failed_hours_insert_no_rows():
    recs, fails, _ = build([place(hours="점포별 상이")], [theme(["맛집·카페"])], REGIONS, CATS)
    assert recs[0]["hours"] == [] and recs[0]["closures"] == []
    assert fails[0]["partial"] is False


def test_quiz_mission_with_unverified_answer():
    rows = mission_rows(place(mis="지어진 해는? [출처: https://a.b/c]", ans="1923년 (확인 필요)"))
    assert rows[0]["mission_type"] == "퀴즈"
    assert rows[0]["accepted_answers"] == ["1923년"]
    assert rows[0]["answer_verified"] is False
    assert rows[0]["source_url"] == "https://a.b/c"
    assert "출처" not in rows[0]["prompt"]


def test_photo_mission():
    assert mission_rows(place(mis="칼국수 한 그릇 인증샷"))[0]["mission_type"] == "사진"


def test_transit_after_midnight_and_return_fare():
    rows = build_transit([
        {"seg": "대전 → 세종", "r": "세종", "dir": "가는 편", "mode": "BRT", "min": 40, "fare": 1700,
         "first": "06:00", "last": "24:35", "headway": "하루 100회", "book": "__NO__", "note": None,
         "src": None, "chk": None},
        {"seg": "세종 → 대전", "r": "세종", "dir": "오는 편", "mode": "BRT", "min": 40, "fare": None,
         "first": None, "last": "23:40 (오송역 출발)", "headway": None, "book": "__NO__", "note": None,
         "src": None, "chk": None},
    ], REGIONS)
    assert (rows[0]["last_departure"], rows[0]["last_departure_next_day"]) == ("00:35", True)
    assert rows[0]["daily_count"] == 100
    assert (rows[1]["fare"], rows[1]["fare_is_estimate"]) == (1700, True)
    assert rows[1]["last_departure"] == "23:40"
    assert "막차 원문" in rows[1]["note"]


def test_reimport_keeps_story_and_source_notes():
    """다시 가져와도 TourAPI 개요(story)·태그 재료와 note의 출처 줄은 지운다면 안 된다 (12/21 사고)."""
    from scripts.ingest.notion_import import KEEP_NOTE_PREFIXES, place_update_sql

    sql = place_update_sql()
    assert "story = coalesce(excluded.story, places.story)" in sql
    assert "tag_material = coalesce(excluded.tag_material, places.tag_material)" in sql
    assert "note = excluded.note" not in sql
    assert all(p in sql for p in KEEP_NOTE_PREFIXES)
    assert "name = excluded.name" in sql  # 나머지 칸은 노션 값


def test_month_day_list_closure():
    p = place(hours="08:00~18:00, 매월 10·20·30일 휴무")
    recs, fails, _ = build([p], [theme(["맛집·카페"])], REGIONS, CATS)
    assert [c["month_days"] for c in recs[0]["closures"] if c["rule_type"] == "month_days"] == [[10, 20, 30]]
    assert fails == []


def test_extra_regions_only_when_asked():
    # regions.json 밖 지역(v1)은 --extra-regions로 넘긴 목록에 있을 때만 들어간다
    p = place(r="논산")
    assert build([p], [theme(["역사·유산"])], REGIONS, CATS)[0] == []
    assert len(build([p], [theme(["역사·유산"])], REGIONS + ["논산"], CATS)[0]) == 1
