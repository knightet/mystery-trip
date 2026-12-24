"""바로 가는 차(db/seed/direct_routes.json)를 direct_routes에 넣는다.

    .venv\\Scripts\\python -m scripts.ingest.direct_routes            넣을 것만 보기
    .venv\\Scripts\\python -m scripts.ingest.direct_routes --apply    DB에 넣기

- 대전을 거치지 않는 지역 ↔ 지역, 출발지로만 쓰는 도시(서울·부산 등) ↔ 지역(대전 포함). 표는 이 파일 것만 담으므로 통째로 바꾼다
  (한 번에 바꿔서 중간에 빈 표가 보이지 않는다). 몇 번을 돌려도 결과가 같다.
- 한 구간·한 방향에 노선 하나, 매일 다니는 차가 MIN_DAILY편 이상 있는 것만 넣는다.
  그보다 드물면 대전에서 갈아타는 편이 빠를 수 있다.
- 첫차·막차·하루 횟수·걸리는 시간·요금은 시각표에서 구한다 (transit_timetable.columns와 같게).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from scripts.ingest import transit_timetable

SEED = transit_timetable.REPO / "db" / "seed" / "direct_routes.json"
KEY = ("from_region", "to_region")
MIN_DAILY = 4


def load(path: Path = SEED) -> list[dict]:
    rows = transit_timetable.load(path, KEY)
    for r in rows:
        name = f"{r['from_region']}→{r['to_region']}"
        if any(d.get("min") is None for d in r["departures"]):
            raise ValueError(f"걸리는 시간이 없는 차가 있다: {name}")
        if len([d for d in r["departures"] if not d.get("days")]) < MIN_DAILY:
            raise ValueError(f"매일 다니는 차가 {MIN_DAILY}편보다 적다: {name}")
    return rows


def columns(row: dict) -> dict:
    """direct_routes에 쓸 값 (departures 빼고)."""
    own = {k: row[k] for k in (*KEY, "mode", "from_terminal", "to_terminal")}
    out = own | {"fare": row.get("fare")} | transit_timetable.columns(row)
    return out | {"fare_is_estimate": bool(row.get("fare_is_estimate"))}


def apply(conn, rows: list[dict]) -> None:
    from psycopg.types.json import Jsonb

    with conn.transaction():
        conn.execute("delete from direct_routes")
        for row in rows:
            cols = columns(row) | {"departures": Jsonb(row["departures"])}
            marks = ", ".join(["%s"] * len(cols))
            conn.execute(f"insert into direct_routes ({', '.join(cols)}) values ({marks})", list(cols.values()))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    rows = load()
    for r in rows:
        c = columns(r)
        print(f"  {r['from_region']}→{r['to_region']} {r['from_terminal']}→{r['to_terminal']}: {c['daily_count']}편, "
              f"{c['first_departure']}~{c['last_departure']}, {c['minutes']}분")
    if args.apply:
        import psycopg

        from scripts.db_setup import dsn

        with psycopg.connect(dsn(), connect_timeout=15, prepare_threshold=None) as conn:
            apply(conn, rows)
    print(f"{'DB 반영' if args.apply else '넣을 노선'}: {len(rows)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
