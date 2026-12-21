"""카카오 길찾기 실제 키로 길 안내를 한 번 불러 본다 (B9-2, pytest와 따로 돌리는 실서버 확인).

    .venv\\Scripts\\python -m scripts.smoke_route
    .venv\\Scripts\\python -m scripts.smoke_route --from 36.3310,127.4380 --to 36.3277,127.4272

- .env의 KAKAO_REST_API_KEY를 쓴다. 키 값은 화면에 찍지 않는다.
- 카카오 대중교통·도보 경로는 하루 무료 1,000건씩이다. 한 번 돌리면 1건을 쓴다.
- 기본 구간은 데모 D1 첫 이동 (소제동 철도관사촌 → 성심당 본점, DB 좌표). DB가 없으면 --from·--to를 준다.
- 출력은 서버가 앱에 주는 모양 그대로 (serialize_route: 장소 이름·마지막 하차 정류장 없음).
- 결과는 저장하지 않는다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "apps" / "api"))

DEMO_FROM, DEMO_TO = ("대전", "소제동 철도관사촌(솔랑시울길)"), ("대전", "성심당 본점")


def _pt(text: str) -> tuple[float, float]:
    lat, lng = (float(v) for v in text.split(","))
    return lat, lng


def _db_point(region: str, name: str):
    from app.db import connect

    with connect() as conn:
        r = conn.execute("select lat, lng, nearest_stop from places where region=%s and name=%s",
                         [region, name]).fetchone()
    return r


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv(REPO / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="src", help="lat,lng")
    ap.add_argument("--to", dest="dst", help="lat,lng")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    from app import config
    from app.repo.trips import StepRecord
    from app.services.trips import serialize_route
    from app.transit.kakao_route import KakaoRouteClient
    from app.transit.route import RouteService

    key = os.getenv("KAKAO_REST_API_KEY", "").strip()
    if not key:
        print("KAKAO_REST_API_KEY가 없습니다 (.env). 서버는 이때 '경로 없음(NO_KEY)'으로 답합니다.", file=sys.stderr)
        return 2
    name, stop = "(직접 준 좌표)", None
    if args.src and args.dst:
        src, dst = _pt(args.src), _pt(args.dst)
    else:
        if not os.getenv("DATABASE_URL"):
            print("DATABASE_URL이 없습니다. --from·--to를 주세요.", file=sys.stderr)
            return 2
        a, b = _db_point(*DEMO_FROM), _db_point(*DEMO_TO)
        if not a or not b or a["lat"] is None or b["lat"] is None:
            print("데모 장소 좌표가 DB에 없습니다.", file=sys.stderr)
            return 2
        src, dst, name, stop = (a["lat"], a["lng"]), (b["lat"], b["lng"]), DEMO_TO[1], b["nearest_stop"]

    svc = RouteService(KakaoRouteClient(key, config.rules()["route_timeout_sec"]))
    result = svc.find(src, dst)
    step = StepRecord(seq=2, place_id="smoke", status="OPEN", planned_arrive_at=None, planned_leave_at=None,
                      tags=[], missions=[], name=name, category="", lat=dst[0], lng=dst[1],
                      alight_stop=stop, kakao_place_url=None)
    out = serialize_route(step, result)
    for leg in out["legs"]:
        leg["path"] = f"{len(leg['path'])}개 점"  # 화면이 길어지지 않게
    print(json.dumps(out, ensure_ascii=False, indent=2))
    used = svc.calls_today("publictraffic") + svc.calls_today("walk")
    print(f"카카오 호출 (이 실행에서): {used}건 / API마다 하루 {config.rules()['kakao_route_daily_cap']}건")
    return 0 if out["available"] else 1


if __name__ == "__main__":
    sys.exit(main())
