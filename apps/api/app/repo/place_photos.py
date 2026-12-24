"""장소 사진 주소 (data/place_photos.csv: region, name, photo_url, source_url, checked_at).

도착한 장소의 이름 뒤에 깔 사진이다. 모두 한국관광공사 TourAPI의 공공누리 제1유형(출처 표시) 사진이고,
한 장씩 열어 보고 골랐다. 사진 파일은 저장하지 않고 주소만 둔다. 표에 없는 장소는 사진 없이 나간다.
사진은 장소를 바로 알려 주므로 도착 전에는 내보내지 않는다 (serialize_public_step).
"""

from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path

from app.paths import REPO_ROOT

PLACE_PHOTOS_CSV = REPO_ROOT / "data" / "place_photos.csv"


@lru_cache
def load_photos(path: Path = PLACE_PHOTOS_CSV) -> dict[tuple[str, str], str]:
    """(지역, 장소 이름) → 사진 주소. 파일이 없으면 빈 표."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {(r["region"], r["name"]): r["photo_url"].strip() for r in csv.DictReader(f)}


def place_photo(region: str, name: str) -> str | None:
    return load_photos().get((region, name))
