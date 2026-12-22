"""tourapi_recheck의 바꾸기 규칙 (DB·네트워크 없이)."""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))

from scripts.ingest.tourapi_recheck import (  # noqa: E402
    api_base,
    collect,
    coords,
    intro_text,
    is_third_party,
    note_lines,
    official_url,
)

BASE = "https://example.org/B551011/KorService2"


def test_api_base_drops_operation_and_query():
    assert api_base(BASE + "/searchKeyword2?x=1") == BASE


def test_official_url_has_no_key():
    url = official_url(BASE, "125905")
    assert "contentId=125905" in url and "serviceKey" not in url


def test_third_party_sources_are_replaced_official_kept():
    assert is_third_party("https://info.koreacharts.com/tour/125905/contents.html")
    assert is_third_party("https://www.ktriptips.com/kor/food/133551")
    assert is_third_party(None)
    assert not is_third_party("https://www.geumsan.go.kr/tour/html/sub02/020315.html")


def test_coords_from_mapy_mapx_only_inside_korea():
    assert coords({"mapy": "36.1887", "mapx": "127.1136"}) == (36.1887, 127.1136)
    assert coords({"mapy": "127.1", "mapx": "36.1"}) is None
    assert coords({}) is None


def test_intro_text_reads_food_and_culture_fields():
    hours, rest = intro_text({"opentimefood": "11:00~20:00<br>마지막 주문 19:30",
                              "restdatefood": "매주 월요일", "usetimeculture": "", "restdate": None})
    assert hours == "11:00~20:00 / 마지막 주문 19:30" and rest == "매주 월요일"


def test_collect_and_note_lines_with_fake_fetch():
    def fetch(op, params):
        if op == "detailCommon2":
            return {"response": {"body": {"items": {"item": [
                {"title": "태평식당", "contenttypeid": "39", "mapy": "36.16", "mapx": "127.01",
                 "addr1": "논산"}]}}}}
        return {"response": {"body": {"items": {"item": {"opentimefood": "11:00~20:00",
                                                          "restdatefood": "매주 월요일"}}}}}

    t = {"name": "태평식당", "region": "논산", "contentid": "2913949", "promote": True, "hours_match": True,
         "reason": ""}
    [r] = collect([t], fetch, BASE, "2026-12-21")
    assert r["coords"] == (36.16, 127.01) and r["tour_rest"] == "매주 월요일"
    lines = note_lines(r)
    assert lines[0] == "좌표 출처: TourAPI contentid=2913949 (2026-12-21)"
    assert "검증완료로 올림" in lines[1]


def test_collect_survives_empty_response():
    [r] = collect([{"name": "x", "region": "옥천", "contentid": "1", "promote": False, "hours_match": False,
                    "reason": ""}], lambda op, p: {}, BASE, "2026-12-21")
    assert r["coords"] is None and r["tour_hours"] == ""
