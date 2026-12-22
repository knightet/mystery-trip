"""장소의 영어 이름 (data/place_names_en.csv: region, name, name_en).

앱을 영어로 쓰는 여행자에게는 'Magoksa Temple · 마곡사'처럼 영어와 한국어를 같이 보여 준다.
한국어를 남기는 까닭: 간판·정류장을 찾거나 기사님께 보여 줄 때 필요하다.
영어 이름은 팀이 번역한 값이다 (로마자 + 뜻). 표에 없는 장소는 한국어 이름 그대로 나간다.
"""

from __future__ import annotations

import csv
from collections import Counter
from functools import lru_cache
from pathlib import Path

from app import config
from app.paths import REPO_ROOT

PLACE_NAMES_CSV = REPO_ROOT / "data" / "place_names_en.csv"
MIN_FIRST_WORD = 5  # 이보다 짧은 첫 낱말('Expo')은 흔한 말이라 이름 조각으로 보지 않는다


@lru_cache
def load_names(path: Path = PLACE_NAMES_CSV) -> dict[tuple[str, str], str]:
    """(지역, 장소 이름) → 영어 이름. 파일이 없으면 빈 표."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {(r["region"], r["name"]): r["name_en"].strip() for r in csv.DictReader(f)}


def english_name(region: str, name: str) -> str | None:
    return load_names().get((region, name))


def shown_name(name: str, name_en: str | None, lang: str) -> str:
    """화면에 낼 이름. 영어 여행이면 '영어 · 한국어'(한국어는 괄호 설명을 뗀다), 아니면 한국어."""
    if lang != "en" or not name_en:
        return name
    return f"{name_en} · {name.split('(')[0].strip() or name}"


def english_parts(name_en: str | None) -> set[str]:
    """도착 전에 새면 안 되는 영어 이름 조각 (소문자): 괄호 앞 전체, 그 장소에만 있는 첫 낱말('Magoksa').

    'National'처럼 여러 장소가 같이 쓰는 첫 낱말과 지역 이름은 장소를 드러내지 않으므로 뺀다.
    """
    if not name_en:
        return set()
    head = name_en.split("(")[0].strip().casefold()
    first = head.split()[0]
    parts = {head}
    if len(first) >= MIN_FIRST_WORD and _first_words()[first] <= 1:
        parts.add(first)
    return parts


@lru_cache
def _first_words() -> Counter[str]:
    regions = [r["name_en"].casefold() for r in config.load("regions.json")["regions"]]
    return Counter([n.casefold().split()[0] for n in load_names().values()] + regions * 2)
