"""시각표(db/seed/transit_timetable.json)를 transit_routes에 넣는다.

    .venv\\Scripts\\python -m scripts.ingest.transit_timetable            바뀔 것만 보기
    .venv\\Scripts\\python -m scripts.ingest.transit_timetable --apply    DB에 넣기

- 노선(지역·방향·출발·도착 터미널)이 DB에 있을 때만 고친다. 없으면 알려 주고 건너뛴다.
- 시각표와 함께 첫차·막차·하루 횟수·출처·확인 날짜를 같은 자료로 맞춘다.
  걸리는 시간·요금은 자료에 있을 때만 고친다 (걸리는 시간은 가운데 값, 요금은 가장 싼 등급).
- 몇 번을 돌려도 결과가 같다. 노션 가져오기가 교통편을 다시 만들므로 그 뒤에 돌린다 (scripts/db_setup.py).
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SEED = REPO / "db" / "seed" / "transit_timetable.json"
KEY = ("region", "direction", "from_terminal", "to_terminal")
DAYS = "월화수목금토일"


def load(path: Path = SEED, key_names: tuple[str, ...] = KEY) -> list[dict]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    seen = set()
    for r in rows:
        key = tuple(r[k] for k in key_names)
        if key in seen:
            raise ValueError(f"같은 노선이 두 번 있다: {key}")
        seen.add(key)
        if not r.get("source_url") or not r.get("checked_at") or not r["departures"]:
            raise ValueError(f"출처·확인 날짜·시각표가 있어야 한다: {key}")
        times = [d["at"] for d in r["departures"]]
        if times != sorted(times) or not all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t) for t in times):
            raise ValueError(f"시각이 HH:MM 순서대로가 아니다: {key}")
        if any(set(d.get("days") or "") - set(DAYS) for d in r["departures"]):
            raise ValueError(f"요일 값이 이상하다: {key}")
    return rows


def columns(row: dict) -> dict:
    """transit_routes에 쓸 값."""
    deps = row["departures"]
    daily = [d for d in deps if not d.get("days")]
    out = {"first_departure": daily[0]["at"], "last_departure": daily[-1]["at"], "last_departure_next_day": False,
           "daily_count": len(daily), "headway_note": f"하루 {len(daily)}회",
           "source_url": row["source_url"], "checked_at": row["checked_at"], "note": row.get("note")}
    minutes = [d["min"] for d in deps if d.get("min") is not None]
    fares = [d["fare"] for d in deps if d.get("fare") is not None]
    if minutes:
        out["minutes"] = round(statistics.median(minutes))
    if fares:
        out |= {"fare": min(fares), "fare_is_estimate": False}
    return out


def apply(conn, rows: list[dict], write: bool) -> int:
    from psycopg.types.json import Jsonb

    done = 0
    for row in rows:
        cols = columns(row)
        where = " and ".join(f"{k} = %s" for k in KEY)
        keys = [row[k] for k in KEY]
        found = conn.execute(f"select count(*) from transit_routes where {where}", keys).fetchone()[0]
        name = f"{row['region']} {row['direction']} {row['from_terminal']}→{row['to_terminal']}"
        if found != 1:
            print(f"  건너뜀 (DB에 {found}행): {name}")
            continue
        print(f"  {name}: {len(row['departures'])}편, {cols['first_departure']}~{cols['last_departure']}")
        done += 1
        if write:
            sets = ", ".join(f"{c} = %s" for c in cols)
            conn.execute(f"update transit_routes set {sets}, departures = %s where {where}",
                         [*cols.values(), Jsonb(row["departures"]), *keys])
    return done


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    import psycopg

    from scripts.db_setup import dsn

    rows = load()
    with psycopg.connect(dsn(), connect_timeout=15, prepare_threshold=None) as conn:
        n = apply(conn, rows, args.apply)
    print(f"{'DB 반영' if args.apply else '바뀔 노선'}: {n}/{len(rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
