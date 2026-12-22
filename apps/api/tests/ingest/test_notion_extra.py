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
