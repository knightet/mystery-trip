"""GET /api/v1/regions — config/regions.json의 지역 목록 + 지금 코스를 만들 수 있는지.

enabled = 지금 코스 생성에서 고를 수 있는 지역 (candidates.ready_regions, 코스 생성과 같은 기준):
regions.json의 enabled(v0 대상)이고, 검증완료 장소(좌표·머무는 시간 있음)·맛집 수가 rules.json
region_min_verified·region_min_food 이상. 환경변수 DEMO_REGION이 있으면 그 지역만 켜진다
(배포 서버에 지역 고정이 남아 있는지 이 응답으로 바로 알 수 있다).
꺼진 지역도 목록에서 빼지 않고 enabled=false로 보낸다 (계약: 지역 목록 + enabled).
대전·서울처럼 출발·도착만 하는 곳은 코스를 만들지 않으니 enabled=false이고 start_only=true가 함께 간다.
"""

from __future__ import annotations

from app import config
from app.candidates import NoRegionAvailable, ready_regions
from app.repo.places import FakePlaceRepo, PlaceRepo

FIELDS = ("code", "name_ko", "name_en", "enabled")


def list_regions(repo: PlaceRepo) -> dict:
    snap = FakePlaceRepo(repo.places())  # 검증완료만 한 번에 읽어 지역별로 나눠 쓴다
    try:
        ready = set(ready_regions(snap, config.rules()))
    except NoRegionAvailable:  # DEMO_REGION에 없는 지역 이름 → 코스 생성도 NO_COURSE
        ready = set()
    out = []
    for r in config.load("regions.json")["regions"]:
        on = bool(r.get("enabled", True)) and r["name_ko"] in ready
        row = {k: r[k] for k in FIELDS if k != "enabled"} | {"enabled": on}
        out.append(row | ({"start_only": True} if r.get("start_only") else {}))
    return {"regions": out}
