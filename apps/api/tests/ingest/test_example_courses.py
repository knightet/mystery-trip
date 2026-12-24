"""예시 코스 seed (db/seed/example_courses.json) 읽기·이름 → place_id. 네트워크·DB 없음."""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))

from scripts.ingest import example_courses as ex  # noqa: E402

from app import config  # noqa: E402
from app.repo import FakePlaceRepo  # noqa: E402

FIX = REPO / "apps" / "api" / "tests" / "fixtures" / "validator_places.json"


def test_seed_file_is_well_formed():
    courses = ex.load_courses()
    assert courses, "예시 코스가 하나 이상 있어야 한다 (B7 대체 코스)"
    codes = [c["code"] for c in courses]
    assert len(codes) == len(set(codes))
    regions = set(config.start_regions())  # 대전·청주 코스도 남겨 두지만 새 여행에는 쓰지 않는다 (12/24)
    for c in courses:
        assert c["region"] in regions
        assert c["stops"] and all(s["stay_min"] > 0 for s in c["stops"])
        assert {"date", "depart", "return_by", "budget_per_person"} <= set(c["check"])
        req = ex.check_request(c)
        assert req.depart_after < req.return_by and req.male_count + req.female_count == c["party_size"]


def test_resolve_stops_by_region_and_name():
    places = FakePlaceRepo.from_json(FIX).places(verified_only=False)
    ids = {p.name: p.id for p in places}
    course = {
        "region": "대전",
        "stops": [{"name": "성심당 본점", "stay_min": 40}, {"name": "이응노미술관", "stay_min": 60}],
    }
    stops, problems = ex.resolve_stops(course, places)
    assert problems == []
    assert stops == [
        {"seq": 1, "place_id": ids["성심당 본점"], "stay_min": 40},
        {"seq": 2, "place_id": ids["이응노미술관"], "stay_min": 60},
    ]


def test_resolve_stops_reports_missing_wrong_region_and_unverified():
    places = FakePlaceRepo.from_json(FIX).places(verified_only=False)
    unverified = next(p for p in places if p.status != "검증완료")
    other = next(p for p in places if p.region != unverified.region and p.status == "검증완료")
    course = {
        "region": unverified.region,
        "stops": [
            {"name": "없는 곳", "stay_min": 30},
            {"name": other.name, "stay_min": 30},  # 다른 지역 장소
            {"name": unverified.name, "stay_min": 30},
        ],
    }
    stops, problems = ex.resolve_stops(course, places)
    assert stops == []
    assert len(problems) == 3
    assert sum("장소 풀에 없음" in p for p in problems) == 2
    assert any("검증완료 아님" in p for p in problems)


def test_v1_seed_file_is_well_formed():
    # v1 지역(논산·금산·옥천) 예시 코스는 따로 둔다.
    # code가 v0와 겹치지 않고, v0 지역이 섞이지 않는다. regions.json에 있는 지역이어야 한다.
    v1 = ex.load_courses(REPO / "db" / "seed" / "example_courses_v1.json")
    v0_codes = {c["code"] for c in ex.load_courses()}
    assert v1 and not ({c["code"] for c in v1} & v0_codes)
    for c in v1:
        assert c["region"] in {"논산", "금산", "옥천"} and c["region"] in config.enabled_regions()
        assert c["stops"] and all(s["stay_min"] > 0 for s in c["stops"])
        req = ex.check_request(c)
        assert req.depart_after < req.return_by and req.male_count + req.female_count == c["party_size"]
