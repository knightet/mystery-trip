r"""DB의 장소로 list_candidates를 지역별로 불러 places_sample.json을 새로 만든다 (DB가 기준).

  .venv\Scripts\python eval\dump_candidates.py [--date 2026-12-23]

- DATABASE_URL은 저장소 루트 .env에서 읽는다. 주소·키·연결 오류 문구는 출력하지 않는다.
- DATABASE_URL이 없으면 만들지 않는다 (없으면 서버 코드가 가짜 데이터로 바꿔 쓰기 때문).
- 지역은 config/regions.json에서 켜진 곳 전부. pytest는 이 스크립트가 만든 파일만 읽는다 (DB 없이).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "apps" / "api"))

from agent_io import GenerateRequest  # noqa: E402
from app.config import enabled_regions  # noqa: E402
from app.db import database_url  # noqa: E402
from app.services.tools import build_tools  # noqa: E402
from app.validator import TravelUnavailable  # noqa: E402

OUT = REPO_ROOT / "apps" / "api" / "tests" / "agent" / "fixtures" / "places_sample.json"
WEEKDAYS = "월화수목금토일"


def no_travel(from_id, to_id, depart_at):
    """list_candidates는 이동 시간을 안 쓴다. TMAP 등 외부 호출이 일어나지 않게 막는다."""
    raise TravelUnavailable("dump_candidates는 이동 시간을 조회하지 않는다")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="2026-12-23")
    ap.add_argument("--budget", type=int, default=50000)
    args = ap.parse_args()

    if not database_url():
        print("DATABASE_URL이 없다. 저장소 루트 .env에 넣고 다시 실행하라.")
        return 1

    trip_date = date.fromisoformat(args.date)
    request = GenerateRequest(
        male_count=1,
        female_count=1,
        budget_per_person=args.budget,
        trip_date=trip_date,
        depart_after=datetime.fromisoformat(f"{trip_date}T09:00:00+09:00"),
        return_by=datetime.fromisoformat(f"{trip_date}T21:00:00+09:00"),
        intensity="NORMAL",
        reveal_mode="FULL",
        seed=1,
    )

    rows: list[dict] = []
    for region in enabled_regions():
        try:
            tools = build_tools(None, request, region=region, travel=no_travel)
        except Exception as e:  # noqa: BLE001 — 오류 문구에 접속 정보가 있을 수 있어 종류만 출력한다
            print(f"{region}: 실패 ({type(e).__name__})")
            return 2
        got = tools.list_candidates(request)
        print(f"{region}: {len(got)}곳")
        rows += [c.model_dump(mode="json") for c in got]

    data = {
        "trip_date": trip_date.isoformat(),
        "weekday": WEEKDAYS[trip_date.weekday()],
        "about": "eval/dump_candidates.py가 DB(list_candidates)에서 만든 파일. 직접 고치지 말고 다시 실행한다.",
        "candidates": rows,
    }
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"저장: {OUT.relative_to(REPO_ROOT)} (총 {len(rows)}곳)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
