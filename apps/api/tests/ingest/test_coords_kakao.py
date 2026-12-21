"""B4 좌표·카카오 id 매칭 (녹화한 응답 fixtures, 네트워크 없음).

fixtures 모양은 TourAPI·카카오 공식 문서의 응답 예시를 따른 것이다. 키 승인 뒤 실제 응답을 녹화해 바꾼다.
"""

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))

from scripts.ingest import kakao_ids, tourapi_coords  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


def fixture(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def test_tourapi_mapx_is_lng_mapy_is_lat():
    items = tourapi_coords.tour_items(fixture("tourapi_search_gapsa.json"))
    item, cands = tourapi_coords.match_tour("갑사·오리숲", "공주", items)
    assert item["contentid"] == "100001"
    assert len(cands) == 2  # 다른 지역(경북) 결과는 빠짐
    assert tourapi_coords.tour_coords(item) == (36.3727, 127.1897)


def test_empty_result_goes_to_review(tmp_path):
    def fetch(_):
        return fixture("tourapi_search_empty.json")

    done, review = tourapi_coords.resolve([{"name": "없는 곳", "region": "대전"}], fetch, {})
    assert done == [] and review[0]["reason"] == "맞는 결과 없음"


def test_many_matches_go_to_review():
    items = [
        {"title": "공산성", "addr1": "충청남도 공주시 웅진로 280", "mapx": "127.12", "mapy": "36.46",
         "contentid": "1"},
        {"title": "공산성", "addr1": "충청남도 공주시 금성동", "mapx": "127.13", "mapy": "36.47",
         "contentid": "2"},
    ]
    item, cands = tourapi_coords.match_tour("공산성", "공주", items)
    assert item is None and len(cands) == 2


def test_manual_fallback_and_bad_rows(tmp_path):
    csv_path = tmp_path / "coords_manual.csv"
    csv_path.write_text(
        "name,region,lat,lng,source_url\n"
        "성심당 본점,대전,36.3277,127.4273,https://www.sungsimdang.co.kr\n"
        "뒤바뀐 곳,대전,127.4,36.3,https://x\n"
        "출처 없음,대전,36.3,127.4,\n",
        encoding="utf-8-sig",
    )
    manual = tourapi_coords.load_manual(csv_path)
    assert list(manual) == [("성심당 본점", "대전")]
    done, review = tourapi_coords.resolve([{"name": "성심당 본점", "region": "대전"}], None, manual)
    assert done[0]["coord_source"] == "manual" and done[0]["lat"] == 36.3277
    assert review == []


def test_kakao_keeps_only_id_and_url():
    docs = fixture("kakao_keyword_sungsimdang.json")["documents"]
    doc, _ = kakao_ids.match_kakao("성심당 본점", "대전", docs)
    kept = kakao_ids.keep_only_allowed(doc)
    assert kept == {"kakao_place_id": "17733090", "kakao_place_url": "http://place.map.kakao.com/17733090"}


def test_kakao_resolve_writes_no_coords_or_names():
    docs = fixture("kakao_keyword_sungsimdang.json")["documents"]
    done, _ = kakao_ids.resolve([{"name": "성심당 본점", "region": "대전"}], lambda q, lat, lng: docs)
    assert set(done[0]) == {"name", "region", "kakao_place_id", "kakao_place_url"}
    assert done[0]["name"] == "성심당 본점"  # 우리 장소 이름 (카카오 이름 아님)


def test_picks_win_over_search_and_bad_rows_dropped(tmp_path):
    pick = tmp_path / "coords_tourapi_pick.csv"
    pick.write_text(
        "name,region,contentid,title,lat,lng\n"
        "성심당 본점,대전,1796079,성심당,36.3276854798,127.4272238276\n"
        "뒤바뀐 곳,대전,1,x,127.4,36.3\n"
        "번호 없음,대전,,x,36.3,127.4\n",
        encoding="utf-8",
    )
    picks = tourapi_coords.load_picks(pick)
    assert set(picks) == {("성심당 본점", "대전")}

    def fetch(_k):
        raise AssertionError("고른 값이 있으면 검색하지 않는다")

    done, review = tourapi_coords.resolve([{"name": "성심당 본점", "region": "대전"}], fetch, {}, picks)
    assert not review
    assert done[0]["coord_source"] == "tourapi"
    assert done[0]["source_url"] == "TourAPI contentid=1796079"
    assert (round(done[0]["lat"], 4), round(done[0]["lng"], 4)) == (36.3277, 127.4272)


def test_kakao_loose_match_must_start_with_our_name():
    """이름이 가운데 들어 있기만 한 가게는 고르지 않는다 (청주 상당산성 → 근처 카페로 잡힌 사고)."""
    addr = "충북 청주시 상당구 산성동 1"
    cafe = {"id": "1", "place_name": "컵넛 청주상당산성점", "address_name": addr, "place_url": "u1"}
    doc, _ = kakao_ids.match_kakao("청주 상당산성", "청주", [cafe])
    assert doc is None
    boat = {"id": "2", "place_name": "부여백마강유람선", "address_name": "충남 부여군 부여읍 구교리 1",
            "place_url": "u2"}
    doc, _ = kakao_ids.match_kakao("백마강 유람선(구드래나루터)", "부여", [boat])
    assert doc["id"] == "2"  # 지역 이름 머리는 떼고 비교


def test_relink_only_when_coords_match():
    """좌표는 있는데 출처 메모가 지워진 장소: 다시 찾은 결과의 좌표가 DB 좌표와 같을 때만 출처를 잇는다."""
    def fetch(_):
        return fixture("tourapi_search_gapsa.json")

    same = {"name": "갑사·오리숲", "region": "공주", "lat": 36.3727, "lng": 127.1897}
    moved = {**same, "lat": 36.4}
    linked, missed = tourapi_coords.relink([same, moved], fetch, {})
    assert [d["source_url"] for d in linked] == ["TourAPI contentid=100001"]
    assert missed == [{"name": "갑사·오리숲", "region": "공주", "reason": "좌표가 다른 결과"}]


def test_kakao_picks_win_without_search(tmp_path):
    """사람이 고른 id가 검색보다 먼저다. 쉼표 든 이름은 따옴표로, 숫자 아닌 id는 버린다."""
    pick = tmp_path / "kakao_pick.csv"
    pick.write_text(
        "name,region,kakao_place_id\n"
        '"온천칼국수 (봉명동, 물총칼국수)",대전,27392262\n'
        "이상한 줄,대전,abc\n",
        encoding="utf-8",
    )
    picks = kakao_ids.load_picks(pick)
    assert picks == {("온천칼국수 (봉명동, 물총칼국수)", "대전"): "27392262"}

    def no_search(*_):
        raise AssertionError("고른 곳은 검색하지 않는다")

    name = "온천칼국수 (봉명동, 물총칼국수)"
    done, review = kakao_ids.resolve([{"name": name, "region": "대전"}], no_search, picks)
    assert done == [{"name": name, "region": "대전", "kakao_place_id": "27392262",
                     "kakao_place_url": "http://place.map.kakao.com/27392262"}]
    assert review == []
