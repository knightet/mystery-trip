"""장소 사진 (data/place_photos.csv): 도착한 뒤에만 주소가 나간다."""

import csv
import json
from dataclasses import replace
from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest

from app.repo.place_names import load_names
from app.repo.place_photos import PLACE_PHOTOS_CSV, load_photos, place_photo
from tests.test_trips import client, registry, repo, start, valid  # noqa: F401

PHOTO = "https://tong.visitkorea.or.kr/cms/resource/00/1_image2_1.jpg"


def test_photos_file_is_clean():
    with PLACE_PHOTOS_CSV.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(load_photos()) > 200  # 같은 장소가 두 번 없다
    for r in rows:
        assert (r["region"], r["name"]) in load_names(), r["name"]  # 장소 이름을 잘못 적으면 사진이 안 나온다
        url = urlparse(r["photo_url"])
        assert (url.scheme, url.hostname) == ("https", "tong.visitkorea.or.kr"), r["photo_url"]
        source = parse_qs(urlparse(r["source_url"]).query)
        assert source["contentId"][0].isdigit() and "serviceKey" not in source  # 키를 적지 않는다
        date.fromisoformat(r["checked_at"])


def test_place_without_a_photo():
    assert place_photo("대전", "없는 장소") is None


@pytest.mark.parametrize("mode", ["FULL", "PARTIAL", "RANDOM"])
def test_photo_only_after_arrival(client, registry, repo, monkeypatch, mode):  # noqa: F811
    monkeypatch.setattr(repo, "_places", [replace(p, photo_url=PHOTO) for p in repo._places])
    data = start(client, mode)
    assert "photo_url" not in json.dumps(data) and PHOTO not in json.dumps(data)
    base = f"/api/v1/trips/{data['share_code']}"
    arrived = client.post(f"{base}/steps/1/arrive").json()
    valid(registry, "ArriveResponse", arrived)
    assert arrived["step"]["photo_url"] == PHOTO
    trip = client.get(base).json()
    valid(registry, "TripPublic", trip)
    assert [s.get("photo_url") for s in trip["steps"]] == [PHOTO, None, None]
    assert all("photo_url" not in s for s in trip["steps"][1:])
