"""Supabase DB 한 번에 세팅 (B1 적용 + B3 가져오기 + B4 좌표 + 이야기 재료 + 점검).

    .venv\\Scripts\\python -m scripts.db_setup                 마이그레이션 + seed + 노션 가져오기 + 직접 입력 좌표 + 점검
    .venv\\Scripts\\python -m scripts.db_setup --schema-only   마이그레이션 + seed만
    .venv\\Scripts\\python -m scripts.db_setup --check         바꾸지 않고 표 행 수·지역 점검만

- 저장소 루트 .env의 DATABASE_URL(Supabase Session pooler 주소)을 쓴다. 값은 출력하지 않는다.
- 몇 번을 돌려도 같은 결과다 (마이그레이션·seed·가져오기 모두 다시 돌려도 중복 없음).
- 노션 가져오기는 data/raw/notion_*_v0.json이 있을 때만 한다 (공개 저장소라 이 파일은 커밋하지 않는다).
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MIGRATIONS = REPO / "db" / "migrations"
SEEDS = REPO / "db" / "seed"
RAW = REPO / "data" / "raw"

TABLES = ["places", "place_hours", "closure_rules", "place_missions", "holidays", "transit_routes", "direct_routes",
          "example_courses", "generations", "trips", "trip_steps", "travel_cache", "eval_runs"]


def dsn() -> str:
    from dotenv import load_dotenv

    load_dotenv(REPO / ".env")
    url = os.getenv("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL이 없습니다. 저장소 루트 .env에 Supabase Session pooler 주소를 넣으세요.")
    return url


def run_sql_files(url: str, files: list[Path]) -> None:
    import psycopg

    with psycopg.connect(url, autocommit=True, connect_timeout=15, prepare_threshold=None) as conn:
        for f in files:
            conn.execute(f.read_text(encoding="utf-8"))
            print(f"  적용: {f.relative_to(REPO)}")


def check(url: str) -> None:
    import psycopg

    with psycopg.connect(url, connect_timeout=15, prepare_threshold=None) as conn:
        print("표 행 수:")
        for t in TABLES:
            n = conn.execute(f"select count(*) from {t}").fetchone()[0]
            print(f"  {t:16s} {n}")
        no_rls = conn.execute(
            "select relname from pg_class c join pg_namespace n on n.oid = c.relnamespace "
            "where n.nspname = 'public' and c.relkind = 'r' and not c.relrowsecurity").fetchall()
        print("RLS 꺼진 표:", ", ".join(r[0] for r in no_rls) or "없음")
        print("지역별 (coverage_by_region):")
        rows = conn.execute("select region, verified, verified_food, waiting_coords, total "
                            "from coverage_by_region order by region").fetchall()
        for r in rows:
            print(f"  {r[0]}: 검증완료 {r[1]} (맛집 {r[2]}) / 좌표 기다림 {r[3]} / 전체 {r[4]}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--schema-only", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    url = dsn()

    if args.check:
        check(url)
        return 0

    print("1) 마이그레이션·seed")
    run_sql_files(url, sorted(MIGRATIONS.glob("*.sql")) + sorted(SEEDS.glob("*.sql")))
    if args.schema_only:
        check(url)
        return 0

    from scripts.ingest import (
        direct_routes,
        notion_extra,
        notion_import,
        tourapi_coords,
        tourapi_overview,
        transit_timetable,
    )

    if (RAW / "notion_places_v0.json").exists():
        print("2) 노션 가져오기")
        notion_import.main([])
    else:
        print("2) data/raw/notion_places_v0.json이 없어 가져오기를 건너뜀")
    print("2-0) 노션 밖 보강 장소·교통편 (data/notion_extra.json)")
    notion_extra.main(["--apply"])
    print("2-1) 교통편 시각표 (db/seed/transit_timetable.json)")
    transit_timetable.main(["--apply"])
    print("2-2) 바로 가는 차 (db/seed/direct_routes.json)")
    direct_routes.main(["--apply"])
    print("3) 직접 입력 좌표 (data/raw/coords_manual.csv)")
    tourapi_coords.main(["--manual-only", "--apply"])
    if tourapi_overview.CACHE.exists():
        print("4) 이야기 재료 (data/raw/tour_overview.json 저장본, API 안 부름)")
        tourapi_overview.main(["--cached-only", "--apply"])
    print("5) 점검")
    check(url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
