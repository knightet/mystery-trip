"""packages/contracts/config/*.json 읽기. 규칙 숫자·지역·카테고리는 여기서만 얻는다."""

import json
from functools import lru_cache

from app.paths import CONFIG_DIR


@lru_cache
def load(name: str) -> dict:
    return json.loads((CONFIG_DIR / name).read_text(encoding="utf-8"))


def rules() -> dict:
    return load("rules.json")


def start_regions() -> list[str]:
    """떠나고 돌아올 수 있는 지역. 대전·서울처럼 코스는 만들지 않는 곳(start_only)도 있다."""
    return [r["name_ko"] for r in load("regions.json")["regions"] if r.get("enabled", True)]


def start_stations() -> dict[str, str]:
    """출발·도착 지역 → 대표로 떠나는 역·터미널 (좌표는 data/terminals.csv)."""
    return load("start_stations.json")["stations"]


def enabled_regions() -> list[str]:
    """코스를 만드는 지역 (인구감소지역)."""
    away = {r["name_ko"] for r in load("regions.json")["regions"] if r.get("start_only")}
    return [r for r in start_regions() if r not in away]


def enabled_categories() -> list[str]:
    return [c["name_ko"] for c in load("categories.json")["categories"] if c.get("enabled", True)]
