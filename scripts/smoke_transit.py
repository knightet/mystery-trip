"""실제 DB로 이동 시간(B6)을 확인한다 (pytest와 따로).

    .venv\\Scripts\\python -m scripts.smoke_transit            # 거리 추정 + 캐시 읽기만 (TMAP 0회)
    .venv\\Scripts\\python -m scripts.smoke_transit --tmap     # 데모 구간 하나를 TMAP으로 (하루 10건 중 최대 1건)

출력: 데모 구간 id가 풀렸는지, 지역별 장소 사이 추정 몇 개, travel_cache 오늘 TMAP 수.
키 값·DATABASE_URL은 출력하지 않는다.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "apps" / "api"))


def main(argv: list[str] | None = None) -> int:
    from app.clock import now_kst
    from app.config import enabled_regions
    from app.repo import PgPlaceRepo
    from app.transit import PgTravelCache, build_travel_service
    from app.transit.service import _start_of_day

    ap = argparse.ArgumentParser()
    ap.add_argument("--tmap", action="store_true", help="데모 구간 하나를 TMAP으로 부른다 (키가 있을 때)")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    repo = PgPlaceRepo()
    svc = build_travel_service(repo)
    names = {p.id: f"{p.region}/{p.name}" for p in repo.places(verified_only=False)}
    now = now_kst()
    print(f"TMAP 키 {'있음' if svc.tmap else '없음'} · 좌표 {len(svc.points)}곳 · 데모 구간 {len(svc.demo_legs)}개")
    for a, b in sorted(svc.demo_legs):
        print(f"  데모 {names[a]} → {names[b]}")

    for region in enabled_regions():
        ids = [p.id for p in repo.places(region=region) if p.id in svc.points][:3]
        for a, b in zip(ids, ids[1:], strict=False):
            leg = svc(a, b, now)
            print(f"  {names[a]} → {names[b].split('/')[1]}: {leg.mode} {leg.minutes}분 {leg.fare}원 ({leg.provider})")

    cache = svc.cache or PgTravelCache()
    print(f"travel_cache 오늘 TMAP {cache.count_since('tmap', _start_of_day(now))}건")

    if args.tmap:
        if svc.tmap is None:
            print("TMAP_APP_KEY가 비어 있어 TMAP을 부르지 않았다")
            return 1
        a, b = sorted(svc.demo_legs)[0]
        leg = svc(a, b, now)
        again = svc(a, b, now)
        print(f"  TMAP {names[a]} → {names[b]}: {leg.mode} {leg.minutes}분 {leg.fare}원 ({leg.provider})")
        print(f"  같은 구간 다시: {again.provider}, 이번 실행 실제 호출 {svc.tmap_calls}회")
    return 0


if __name__ == "__main__":
    sys.exit(main())
