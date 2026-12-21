"""데모 코스 장소 사본 만들기 (B11): DB → db/seed/demo.sql.

    .venv\\Scripts\\python -m scripts.ingest.demo_seed            (무엇을 담을지 요약만)
    .venv\\Scripts\\python -m scripts.ingest.demo_seed --write    (db/seed/demo.sql을 다시 씀)

- 12/21부터 DB가 장소 원본이다 (안건 11). 데모 코스(D1·D2, db/seed/example_courses.json의 "demo" 키) 장소의
  places·place_hours·closure_rules·place_missions를 출처(source_url)·확인일(checked_at)과 함께 SQL로 남긴다.
  데모 전에 누가 장소 값을 잘못 바꿔도 이 파일을 Supabase SQL editor에서 돌리면 데모 장소가 사본대로 돌아온다.
- DB는 읽기만 한다. demo.sql을 실제 DB에 돌리는 일은 사람이 한다.
- demo.sql: 장소는 (name, region) 기준 upsert, 운영시간·휴무·미션은 그 장소 것만 지우고 다시 넣는다 (몇 번 돌려도 같음).
- 담지 않는 칸: story(TourAPI 개요 글), notion_url, created_at·updated_at. 카카오 값은 저장이 허락된 kakao_place_id·url만 있다.
- 예시 코스 행(DEMO-D1·D2)은 이름 → place_id 변환이 필요해 scripts.ingest.example_courses --apply로 넣는다.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "apps" / "api"))
OUT = REPO / "db" / "seed" / "demo.sql"

SKIP = {"created_at", "updated_at", "story", "notion_url"}
CHILDREN = ("place_hours", "closure_rules", "place_missions")


def columns(conn, table: str) -> list[str]:
    rows = conn.execute(
        "select column_name from information_schema.columns where table_schema = 'public' and table_name = %s "
        "order by ordinal_position", [table]).fetchall()
    return [r["column_name"] for r in rows if r["column_name"] not in SKIP]


def demo_keys() -> list[tuple[str, str]]:
    from scripts.ingest import demo_check, example_courses

    return list(dict.fromkeys((c["region"], s["name"]) for c in demo_check.demo_courses(example_courses.load_courses())
                              for s in c["stops"]))


def build_sql(conn, keys: list[tuple[str, str]], now: datetime) -> tuple[str, dict]:
    from psycopg import sql

    def lit(v) -> str:
        return sql.Literal(v).as_string(conn)

    pcols = columns(conn, "places")
    places = []
    for region, name in keys:
        row = conn.execute(f"select {', '.join(pcols)} from places where region = %s and name = %s",
                           [region, name]).fetchone()
        if row is None:
            raise SystemExit(f"장소 풀에 없음: {region} {name}")
        places.append(row)
    counts = {"places": len(places)}
    out = [
        "-- db/seed/demo.sql — 데모 코스(D1·D2) 장소 사본 (B11).",
        "-- 손으로 고치지 말고 scripts/ingest/demo_seed.py --write로 다시 만든다.",
        f"-- 만든 때: {now.isoformat(timespec='minutes')} (DB가 원본, 12/21 안건 11). 장소: "
        + ", ".join(f"{r}/{n}" for r, n in keys),
        "-- 출처는 각 행의 source_url, 확인일은 checked_at. 점검: scripts/ingest/demo_check.py",
        "begin;",
        "",
        "-- places: (name, region) 기준 upsert",
    ]
    upd = ", ".join(f"{c} = excluded.{c}" for c in pcols if c not in ("id", "name", "region"))
    for row in places:
        out.append(f"insert into places ({', '.join(pcols)}) values ({', '.join(lit(row[c]) for c in pcols)})\n"
                   f"  on conflict (name, region) do update set {upd}, updated_at = now();")
    for table in CHILDREN:
        cols = [c for c in columns(conn, table) if c not in ("id", "place_id")]
        out += ["", f"-- {table}: 데모 장소 것만 지우고 다시 넣는다"]
        n = 0
        for row in places:
            pid = f"(select id from places where region = {lit(row['region'])} and name = {lit(row['name'])})"
            out.append(f"delete from {table} where place_id = {pid};")
            for child in conn.execute(f"select {', '.join(cols)} from {table} where place_id = %s order by id",
                                      [row["id"]]).fetchall():
                out.append(f"insert into {table} (place_id, {', '.join(cols)}) values "
                           f"({pid}, {', '.join(lit(child[c]) for c in cols)});")
                n += 1
        counts[table] = n
    out += ["", "commit;", ""]
    return "\n".join(out), counts


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv(REPO / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="db/seed/demo.sql을 다시 쓴다")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if not os.getenv("DATABASE_URL"):
        print("DATABASE_URL이 없습니다.", file=sys.stderr)
        return 2

    from app.clock import now_kst
    from app.db import connect

    keys = demo_keys()
    with connect() as conn:
        text, counts = build_sql(conn, keys, now_kst())
    print("데모 장소 " + ", ".join(n for _, n in keys))
    print("담을 행 " + ", ".join(f"{t} {n}" for t, n in counts.items()))
    if args.write:
        OUT.write_text(text, encoding="utf-8", newline="\n")
        print(f"썼음: {OUT.relative_to(REPO)} ({len(text.splitlines())}줄)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
