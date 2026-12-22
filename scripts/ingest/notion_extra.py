"""노션 밖에서 보강한 장소·교통편 넣기: data/notion_extra.json → places·place_hours·closure_rules·place_missions·transit_routes.

    .venv\\Scripts\\python -m scripts.ingest.notion_extra            (미리보기만)
    .venv\\Scripts\\python -m scripts.ingest.notion_extra --apply    (DB에 씀)

- 12/21부터 DB가 원본이다 (안건 11). 노션에 없는 장소·교통편을 공식 출처로 더할 때 이 파일에 적는다.
- 칸은 노션 내보내기와 같고, notion_import의 build·build_transit·write_db를 그대로 쓴다 (같은 파서·같은 upsert).
  다시 돌려도 중복이 생기지 않는다. 노션 가져오기는 이 장소를 지우지 않는다 ((name, region) upsert).
- 좌표는 TourAPI mapy·mapx만 적는다 (contentid 필수). coord_source='tourapi', note에 '좌표 출처: TourAPI contentid=N'.
- 장소의 카테고리·동행 등은 같은 파일의 themes(노션 재분류 DB 모양)에서 'u'로 찾는다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from scripts.ingest.notion_import import (
    build,
    build_transit,
    load_config_names,
    parse_coords,
    write_db,
)

REPO = Path(__file__).resolve().parents[2]
EXTRA = REPO / "data" / "notion_extra.json"


def load(path: Path = EXTRA) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    places, themes = data.get("places", []), data.get("themes", [])
    theme_urls = {u for t in themes for u in t.get("pool") or []}
    for p in places:
        key = f"{p.get('r')} {p.get('name')}"
        if not (p.get("src") and p.get("chk")):
            raise ValueError(f"출처·확인 날짜가 있어야 한다: {key}")
        if not (p.get("contentid") and parse_coords(p.get("xy"))):
            raise ValueError(f"좌표는 TourAPI contentid와 함께 '위도, 경도'로 적는다: {key}")
        if p["u"] not in theme_urls:
            raise ValueError(f"themes에 카테고리 행이 없다: {key}")
    for t in data.get("transit", []):
        if not (t.get("src") and t.get("chk")):
            raise ValueError(f"교통편에 출처·확인 날짜가 있어야 한다: {t.get('seg')}")
    return data


def records(data: dict) -> tuple[list[dict], list[dict], list[dict]]:
    """notion_import와 같은 규칙으로 바꾼 장소 기록, 교통편, 파싱 문제."""
    regions = load_config_names("regions.json")
    categories = load_config_names("categories.json")
    by_name = {(p["name"].strip(), p["r"]): p for p in data.get("places", [])}
    recs, failures, _ = build(data.get("places", []), data.get("themes", []), regions, categories)
    for rec in recs:
        place = rec["place"]
        src = by_name[(place["name"], place["region"])]
        place["coord_source"] = "tourapi"
        place["notion_url"] = None  # 노션 행이 아니다
        coord_note = f"좌표 출처: TourAPI contentid={src['contentid']} ({src['chk']})"
        place["note"] = "; ".join(x for x in [place["note"], coord_note] if x)
    transit = build_transit(data.get("transit", []), regions)
    return recs, transit, failures


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true", help="DB에 쓴다")
    ap.add_argument("--file", type=Path, default=EXTRA)
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    recs, transit, failures = records(load(args.file))
    for rec in recs:
        p = rec["place"]
        print(f"  장소 {p['region']} {p['name']} [{p['status']}] {'·'.join(p['categories'])}, "
              f"운영시간 {len(rec['hours'])}줄, 휴무 {len(rec['closures'])}줄, 미션 {len(rec['missions'])}개")
    for t in transit:
        print(f"  교통 {t['region']} {t['direction']} {t['mode']} {t['from_terminal']} → {t['to_terminal']}"
              f" {t['first_departure']}~{t['last_departure']}{' (다음 날)' if t['last_departure_next_day'] else ''}")
    for f in failures:
        print(f"  파싱 문제: {f['place_name']} {f['column']} {f['reason']}")
    if failures and any(not f["partial"] for f in failures):
        print("통째로 못 바꾼 줄이 있어 넣지 않는다.", file=sys.stderr)
        return 2
    if not args.apply:
        return 0
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        from dotenv import load_dotenv

        load_dotenv(REPO / ".env")
        dsn = os.getenv("DATABASE_URL")
    if not dsn:
        print("DATABASE_URL이 없습니다.", file=sys.stderr)
        return 2
    print("DB 반영:", write_db(recs, transit, dsn))
    return 0


if __name__ == "__main__":
    sys.exit(main())
