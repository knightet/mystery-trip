"""GET /api/v1/regions — config/regions.json의 지역 목록 + 지금 코스를 만들 수 있는지.

enabled = regions.json의 enabled(v0 대상) 이고, 검증완료 장소·맛집 수가 rules.json
region_min_verified·region_min_food 이상일 때 (candidates.region_ready, 코스 생성과 같은 기준).
꺼진 지역도 목록에서 빼지 않고 enabled=false로 보낸다 (계약: 지역 5곳 + enabled).
"""

from __future__ import annotations

from collections import defaultdict

from app import config
from app.candidates import region_ready
from app.repo.places import PlaceRepo

FIELDS = ("code", "name_ko", "name_en", "enabled")


def list_regions(repo: PlaceRepo) -> dict:
    rules = config.rules()
    by_region = defaultdict(list)
    for p in repo.places():  # 검증완료만 (한 번에 읽어 지역별로 나눔)
        by_region[p.region].append(p)
    out = []
    for r in config.load("regions.json")["regions"]:
        on = bool(r.get("enabled", True)) and region_ready(by_region.get(r["name_ko"], []), rules)
        out.append({k: r[k] for k in FIELDS if k != "enabled"} | {"enabled": on})
    return {"regions": out}
