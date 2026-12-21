"""packages/contracts/config/*.json 읽기. 규칙 숫자·지역·카테고리는 여기서만 얻는다."""

import json
from functools import lru_cache

from app.paths import CONFIG_DIR


@lru_cache
def load(name: str) -> dict:
    return json.loads((CONFIG_DIR / name).read_text(encoding="utf-8"))


def rules() -> dict:
    return load("rules.json")


def enabled_regions() -> list[str]:
    return [r["name_ko"] for r in load("regions.json")["regions"] if r.get("enabled", True)]


def enabled_categories() -> list[str]:
    return [c["name_ko"] for c in load("categories.json")["categories"] if c.get("enabled", True)]
