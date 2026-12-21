"""장소 이야기 재료 (TourAPI detailCommon2 overview). 녹화한 응답 모양, 네트워크·DB 없음."""

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))

from scripts.ingest import tourapi_overview as ov  # noqa: E402

FIX = Path(__file__).parent / "fixtures"
BODY = json.loads((FIX / "tourapi_detail_common.json").read_text(encoding="utf-8"))


def test_contentid_from_note():
    assert ov.contentid_from_note("좌표 출처: TourAPI contentid=125949 (2026-12-21)") == "125949"
    assert ov.contentid_from_note("운영시간: 파싱 실패; 좌표 출처: TourAPI contentid=7 (x)") == "7"
    assert ov.contentid_from_note("좌표 출처: https://example.org") is None
    assert ov.contentid_from_note(None) is None


def test_clean_overview_strips_html():
    item = ov.overview_item(BODY)
    assert ov.clean_overview(item["overview"]) == (
        "백제 시대에 쌓은 성이다.\n금강을 끼고 있다.\n\n둘레는 약 2.6km & 성문 4곳."
    )
    assert ov.clean_overview("") is None and ov.clean_overview("<br>") is None


def test_overview_item_handles_empty_and_odd_bodies():
    assert ov.overview_item({"response": {"body": {"items": ""}}}) is None
    assert ov.overview_item({}) is None
    single = {"response": {"body": {"items": {"item": {"contentid": "1", "overview": "글"}}}}}
    assert ov.overview_item(single)["overview"] == "글"


def test_collect_uses_cache_and_fetches_once():
    calls = []

    def fetch(cid):
        calls.append(cid)
        return BODY if cid == "100001" else {"response": {"body": {"items": ""}}}

    cache = {"200": {"title": "저장본", "overview": "이미 받은 개요", "fetched": "2026-12-20"}}
    targets = [
        {"name": "가짜 산성", "region": "공주", "contentid": "100001"},
        {"name": "저장된 곳", "region": "부여", "contentid": "200"},
        {"name": "개요 없는 곳", "region": "대전", "contentid": "300"},
    ]
    done, missing = ov.collect(targets, fetch, cache, "2026-12-21")
    assert calls == ["100001", "300"]  # 저장본(200)은 부르지 않는다
    assert [d["name"] for d in done] == ["가짜 산성", "저장된 곳"]
    assert done[0]["story"].startswith("백제 시대에") and done[0]["fetched"] == "2026-12-21"
    assert missing == [{"name": "개요 없는 곳", "region": "대전", "contentid": "300", "reason": "응답 없음"}]
    assert cache["100001"]["title"] == "가짜 산성"
    # 두 번째 실행은 API 0회
    calls.clear()
    ov.collect(targets[:2], fetch, cache, "2026-12-22")
    assert calls == []


def test_cached_only_never_fetches():
    done, missing = ov.collect([{"name": "a", "region": "대전", "contentid": "9"}], None, {}, "2026-12-21")
    assert done == [] and missing[0]["reason"] == "응답 없음"
