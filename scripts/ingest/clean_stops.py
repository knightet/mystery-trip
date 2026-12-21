"""하차 정류장 칸에서 출처 주소만 빼기 (B11 후속).

    .venv\\Scripts\\python -m scripts.ingest.clean_stops            (바꿀 것만 보여 줌, DB에 안 씀)
    .venv\\Scripts\\python -m scripts.ingest.clean_stops --apply    (DB에 씀)

- places.nearest_stop은 앱 도착 화면에 그대로 나온다. "(출처: https://...)"처럼 출처만 섞인 곳을 고른다.
  고르는 기준과 고친 글은 demo_check.suggest_stop과 같다 ('확인 필요'·'노선 번호 없음' 같은 메모가 있으면 손대지 않음).
- 출처는 버리지 않고 places.note 끝에 "하차 정류장 출처: <주소>"로 옮긴다.
- 12/21부터 DB가 장소 원본이다 (안건 11). 노션은 고치지 않는다. 다시 돌려도 바뀔 것이 없으면 아무것도 안 한다.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "apps" / "api"))

_URLS = re.compile(r"https?://[^\s)\]]+")


def plan_change(stop: str | None, note: str | None) -> tuple[str, str] | None:
    """(새 nearest_stop, 새 note). 바꿀 것이 없으면 None."""
    from scripts.ingest.demo_check import suggest_stop

    new_stop = suggest_stop(stop)
    if new_stop is None or new_stop == stop:
        return None
    urls = [u for u in _URLS.findall(stop or "") if u not in (note or "")]
    moved = "; ".join(f"하차 정류장 출처: {u}" for u in urls)
    new_note = "; ".join(x for x in (note, moved) if x) or None
    return new_stop, new_note


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv(REPO / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="DB에 쓴다")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if not os.getenv("DATABASE_URL"):
        print("DATABASE_URL이 없습니다.", file=sys.stderr)
        return 2

    from app.db import connect

    with connect() as conn:
        rows = conn.execute("select id, region, name, nearest_stop, note from places "
                            "where status = '검증완료' order by region, name").fetchall()
        changes = [(r, c) for r in rows if (c := plan_change(r["nearest_stop"], r["note"])) is not None]
        for r, (stop, note) in changes:
            print(f"- [{r['region']}] {r['name']}\n    전: {r['nearest_stop']}\n    후: {stop}\n"
                  f"    note에 더함: {(note or '')[len(r['note'] or ''):].lstrip('; ')}")
        print(f"바꿀 장소 {len(changes)}곳 (검증완료 {len(rows)}곳 중)")
        if args.apply and changes:
            for r, (stop, note) in changes:
                conn.execute("update places set nearest_stop = %s, note = %s, updated_at = now() where id = %s",
                             [stop, note, r["id"]])
            conn.commit()
            print(f"DB 반영 {len(changes)}곳")
    return 0


if __name__ == "__main__":
    sys.exit(main())
