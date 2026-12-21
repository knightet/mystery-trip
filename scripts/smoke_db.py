"""실제 DB로 list_candidates를 한 번 불러 본다 (pytest와 따로 돌리는 실서버 확인).

    .venv\\Scripts\\python -m scripts.smoke_db --date 2026-12-28 --region 대전
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "apps" / "api"))


def main(argv: list[str] | None = None) -> int:
    from agent_io import GenerateRequest
    from app.candidates import NoRegionAvailable, list_candidates
    from app.clock import KST, today_kst
    from app.db import database_url
    from app.repo import PgPlaceRepo

    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None, help="YYYY-MM-DD (기본: 오늘 KST)")
    ap.add_argument("--region", default=None)
    ap.add_argument("--budget", type=int, default=30000)
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if not database_url():
        print("DATABASE_URL이 없습니다.", file=sys.stderr)
        return 2
    d = date.fromisoformat(args.date) if args.date else today_kst()
    req = GenerateRequest(
        male_count=1, female_count=1, budget_per_person=args.budget, trip_date=d,
        depart_after=datetime(d.year, d.month, d.day, 9, 0, tzinfo=KST),
        return_by=datetime(d.year, d.month, d.day, 21, 0, tzinfo=KST),
        intensity="NORMAL", reveal_mode="PARTIAL", seed=1,
    )
    try:
        res = list_candidates(req, PgPlaceRepo(), region=args.region)
    except NoRegionAvailable as e:
        print("켤 수 있는 지역 없음:", e)
        return 1
    print(f"{d} {res.region}: 후보 {len(res.candidates)}곳 / 뺀 곳 {len(res.excluded)}곳")
    for c in res.candidates:
        w = ", ".join(f"{x.open_at:%H:%M}~{x.close_at:%H:%M}" for x in c.open_windows) or "상시"
        print(f"  {c.score:4} {c.name} [{'·'.join(c.categories)}] {w}")
    for e in res.excluded:
        print(f"  (뺌) {e['name']}: {e['reason']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
