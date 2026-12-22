"""notion_extra: 노션 밖 보강 장소·교통편 파일 읽기·바꾸기 (DB·네트워크 없이)."""

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))

from scripts.ingest.notion_extra import EXTRA, load, records  # noqa: E402


def test_committed_file_builds_verified_places_with_tourapi_coords():
    recs, transit, failures = records(load(EXTRA))
    assert recs and not [f for f in failures if not f["partial"]]
    for rec in recs:
        p = rec["place"]
        assert p["status"] == "검증완료" and p["coord_source"] == "tourapi"
        assert p["lat"] and p["lng"] and p["notion_url"] is None
        assert "좌표 출처: TourAPI contentid=" in p["note"]
        assert p["source_url"] and p["checked_at"] and p["stay_min"]
        assert rec["hours"] and rec["missions"]
    for t in transit:
        assert t["source_url"] and t["checked_at"] and t["first_departure"] and t["last_departure"]


def test_sejong_gets_a_way_home():
    _, transit, _ = records(load(EXTRA))
    home = [t for t in transit if t["region"] == "세종" and t["direction"] == "오는 편"]
    assert home and home[0]["mode"] == "BRT" and home[0]["last_departure_next_day"]


def test_sejong_rides_have_minutes_and_stops():
    """걸리는 시간이나 정류장 좌표가 비면 세종에서 떠나는 코스가 세종 안에서만 만들어진다."""
    from app.repo.places import transit_from
    from app.transit.loader import load_terminal_points
    from app.validator.rides import plan_rides

    _, transit, _ = records(load(EXTRA))
    sejong = [t for t in transit if t["region"] == "세종"]
    assert {(t["direction"], "B1" in t["from_terminal"] + t["to_terminal"]) for t in sejong} == {
        ("가는 편", True), ("가는 편", False), ("오는 편", False)}
    points = load_terminal_points()
    for t in sejong:
        assert 15 <= t["minutes"] <= 90, t["from_terminal"]
        assert "실시간" in t["note"]  # 공식 값이 아니라 잰 값이라고 적혀 있다
        assert {f"terminal:{t['from_terminal']}", f"terminal:{t['to_terminal']}"} <= set(points)
    routes = {"세종": [transit_from(t) for t in sejong]}
    for start, region, end in (("세종", "대전", "세종"), ("대전", "세종", "대전"), ("세종", "대전", "대전")):
        assert plan_rides(lambda r: routes.get(r, []), start, region, end).complete


def _write(tmp_path, data) -> Path:
    path = tmp_path / "extra.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def test_place_without_tourapi_contentid_is_refused(tmp_path):
    data = json.loads(EXTRA.read_text(encoding="utf-8"))
    data["places"][0]["contentid"] = None
    with pytest.raises(ValueError, match="contentid"):
        load(_write(tmp_path, data))


def test_place_without_theme_is_refused(tmp_path):
    data = json.loads(EXTRA.read_text(encoding="utf-8"))
    data["themes"] = []
    with pytest.raises(ValueError, match="themes"):
        load(_write(tmp_path, data))
