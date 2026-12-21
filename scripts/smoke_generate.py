"""코스 만들기(B7) 실서버 확인 — 실제 DB로 POST /api/v1/courses/generate를 한 번 부른다 (pytest와 따로).

    .venv\\Scripts\\python scripts/smoke_generate.py --region 공주 --date 2026-12-22 --mode PARTIAL
    .venv\\Scripts\\python scripts/smoke_generate.py --url https://<배포 주소>     (배포 서버로)

- --url이 없으면 이 컴퓨터에서 앱을 띄워(TestClient) 부른다. DEMO_REGION 대신 --region을 쓴다.
- generations 테이블에 한 줄이 남는다 (실제 요청과 같다).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "apps" / "api"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--region", help="DEMO_REGION처럼 지역 고정 (없으면 seed로 고름)")
    ap.add_argument("--date", default="2026-12-22")
    ap.add_argument("--start", default="09:30")
    ap.add_argument("--end", default="20:00")
    ap.add_argument("--budget", type=int, default=30000)
    ap.add_argument("--intensity", default="NORMAL", choices=["HARD", "NORMAL", "RELAXED"])
    ap.add_argument("--mode", default="FULL", choices=["FULL", "PARTIAL", "RANDOM"])
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--url", help="배포 서버 주소 (없으면 로컬 TestClient)")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    body = {
        "male_count": 1, "female_count": 1, "budget_per_person": args.budget, "trip_date": args.date,
        "depart_after": f"{args.date}T{args.start}:00+09:00", "return_by": f"{args.date}T{args.end}:00+09:00",
        "intensity": args.intensity, "reveal_mode": args.mode, "seed": args.seed,
    }
    t0 = time.monotonic()
    if args.url:
        import httpx

        r = httpx.post(args.url.rstrip("/") + "/api/v1/courses/generate", json=body, timeout=90)
        status, data = r.status_code, r.json()
    else:
        if args.region:
            os.environ["DEMO_REGION"] = args.region
        from app.main import app
        from app.services.generate import load_pipeline
        from fastapi.testclient import TestClient

        print(f"파이프라인: {load_pipeline()[1]} (agent = 소영 님 generate_courses, stub = 임시 조합기)")
        r = TestClient(app).post("/api/v1/courses/generate", json=body)
        status, data = r.status_code, r.json()
    print(f"HTTP {status}, {time.monotonic() - t0:.1f}초")
    if status != 200:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 1
    print(f"generation_id={data['generation_id']} attempts={data['attempts']} fallback={data['fallback']}")
    for c in data["cards"]:
        shown = [p["name"] for p in c["places"]] if "places" in c else c.get("category_sequence", "(지역만)")
        bus = c["outbound_bus"]
        print(f"  [{c['index']}] {c['region']} '{c['title']}' {c['duration_min']}분, 1인 {c['cost']['total']:,}원"
              f"{'(추정)' if c['cost']['is_estimate'] else ''} | {shown}")
        ride = f" {bus['depart_at'][11:16]} {bus['mode']} {bus['fare']:,}원" if bus else ""
        back = (c["return_time"] or "-")[11:16] or "-"
        print(f"      출발 {c['depart_terminal']}{ride} | 마지막 장소 {c['leave_last_place_by'][11:16]}까지 | 귀가 {back}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
