"""저장소·config·.env에서 TravelService를 만든다. B7 build_tools가 요청마다(또는 서버 시작 때) 부른다.

- 장소 좌표: places.lat/lng (TourAPI·직접 입력만)
- 터미널 좌표: data/terminals.csv (name, lat, lng, source, checked_at, note).
  커밋하는 파일이라 Render도 읽는다.
  공공데이터(국토교통부 전국 버스정류장 위치정보)에서 터미널 이름 정류장 좌표를 골라 넣었다 (12/21).
  파일에 없는 터미널은 terminal_access_min 추정. TourAPI 키워드 검색에는 v0 터미널이 없다 (12/21 확인).
- TMAP: TMAP_APP_KEY가 있을 때만. 캐시는 DATABASE_URL이 있으면 travel_cache 테이블.
"""

from __future__ import annotations

import csv
import logging
import os
from pathlib import Path

from dotenv import load_dotenv

from app import config
from app.paths import REPO_ROOT
from app.repo.places import Place, PlaceRepo
from app.transit.cache import PgTravelCache, TravelCache
from app.transit.estimate import Point
from app.transit.local_bus import load_local_buses
from app.transit.service import TravelService
from app.transit.tmap import TmapClient
from app.validator.engine import terminal_key

log = logging.getLogger(__name__)

TERMINALS_CSV = REPO_ROOT / "data" / "terminals.csv"


def place_points(places: list[Place]) -> dict[str, Point]:
    return {p.id: (p.lat, p.lng) for p in places if p.lat is not None and p.lng is not None}


def load_terminal_points(path: Path = TERMINALS_CSV) -> dict[str, Point]:
    """'terminal:이름' → 좌표. 파일이 없으면 빈 dict. 칸: name, lat, lng, source (utf-8-sig)."""
    if not path.exists():
        return {}
    out: dict[str, Point] = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            try:
                name = row["name"].strip()
                lat, lng = float(row["lat"]), float(row["lng"])
            except (KeyError, ValueError, AttributeError):
                continue
            if name and (row.get("source") or "").strip():
                out[terminal_key(name)] = (lat, lng)
    return out


def resolve_demo_legs(places: list[Place], legs_config: dict | None = None) -> set[tuple[str, str]]:
    """demo_legs.json의 (region, name) 쌍을 place_id 쌍으로. 장소 풀에 없는 이름은 경고만."""
    cfg = legs_config if legs_config is not None else config.load("demo_legs.json")
    ids = {(p.region, p.name): p.id for p in places}
    out: set[tuple[str, str]] = set()
    for leg in cfg.get("legs", []):
        a, b = ids.get((leg["region"], leg["from"])), ids.get((leg["region"], leg["to"]))
        if a is None or b is None:
            log.warning("demo_legs: 장소 풀에 없는 이름 %s → %s", leg["from"], leg["to"])
            continue
        out.add((a, b))
    return out


def build_travel_service(
    repo: PlaceRepo,
    *,
    tmap: TmapClient | None = None,
    cache: TravelCache | None = None,
    use_env: bool = True,
) -> TravelService:
    places = repo.places(verified_only=False)
    if use_env:
        load_dotenv(REPO_ROOT / ".env")
        key = os.getenv("TMAP_APP_KEY", "").strip()
        if tmap is None and key:
            tmap = TmapClient(key)
        if cache is None and tmap is not None and os.getenv("DATABASE_URL"):
            cache = PgTravelCache()
    points, rules = {**place_points(places), **load_terminal_points()}, config.rules()
    ids = {(p.region, p.name): p.id for p in places}
    return TravelService(
        points=points,
        rules=rules,
        local_buses=load_local_buses(ids, points, rules),
        routes=[*repo.transit_routes(), *repo.direct_routes()],
        demo_legs=resolve_demo_legs(places),
        tmap=tmap,
        cache=cache,
    )
