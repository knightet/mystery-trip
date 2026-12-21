"""실제 DB로 검증 엔진을 돌려 본다 (pytest와 따로). 후보 앞쪽 몇 곳으로 코스를 만들고 validate.

    .venv\\Scripts\\python -m scripts.smoke_validator --date 2026-12-22 --region 부여 --stops 3

이동 시간은 B6 전까지 쓰는 임시 추정: 장소끼리는 직선거리 × detour_factor, 1.2km까지 도보,
넘으면 시내버스(시속 20km + 환승 여유). 터미널은 좌표가 없어 20분으로 둔다.
"""

from __future__ import annotations

import argparse
import math
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "apps" / "api"))


def main(argv: list[str] | None = None) -> int:
    from agent_io import GenerateRequest, PlanDraft, PlanStop, TravelLeg
    from app.candidates import list_candidates
    from app.clock import KST
    from app.config import rules
    from app.repo import PgPlaceRepo
    from app.validator import load_validation_data, validate

    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="2026-12-22")
    ap.add_argument("--region", default="대전")
    ap.add_argument("--stops", type=int, default=3)
    ap.add_argument("--budget", type=int, default=30000)
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    r = rules()
    est = r["estimate"]
    d = date.fromisoformat(args.date)
    req = GenerateRequest(male_count=1, female_count=1, budget_per_person=args.budget, trip_date=d,
                          depart_after=datetime(d.year, d.month, d.day, 9, 0, tzinfo=KST),
                          return_by=datetime(d.year, d.month, d.day, 21, 0, tzinfo=KST),
                          intensity="NORMAL", reveal_mode="PARTIAL", seed=1)
    repo = PgPlaceRepo()
    cands = list_candidates(req, repo, region=args.region).candidates
    coords = {c.place_id: (c.lat, c.lng) for c in cands}

    def travel(f: str, t: str, at: datetime) -> TravelLeg:
        if f in coords and t in coords:
            (la1, lo1), (la2, lo2) = coords[f], coords[t]
            km = 6371 * 2 * math.asin(math.sqrt(math.sin(math.radians(la2 - la1) / 2) ** 2 + math.cos(
                math.radians(la1)) * math.cos(math.radians(la2)) * math.sin(math.radians(lo2 - lo1) / 2) ** 2))
            km *= est["detour_factor"]
            if km <= est["walk_max_km"]:
                mode, mins, fare = "도보", round(km * 1000 / est["walk_m_per_min"]), 0
            else:
                mode, mins, fare = "시내버스", round(km / 20 * 60) + r["transfer_buffer_min"], 1500
        else:
            km, mode, mins, fare = 0, "시내버스", 20, 1500
        return TravelLeg(from_id=f, to_id=t, mode=mode, minutes=mins, distance_m=round(km * 1000), fare=fare,
                         depart_at=at, arrive_at=at + timedelta(minutes=mins), provider="estimate", is_estimate=True)

    plan = PlanDraft(region=args.region, title="스모크", stops=[PlanStop(place_id=c.place_id, stay_min=c.stay_min)
                                                             for c in cands[: args.stops]])
    names = {c.place_id: c.name for c in cands}
    data = load_validation_data(repo, req, args.region, travel, {c.place_id for c in cands})
    res = validate(plan, data)
    print(f"{d} {args.region} 통과={res.passed} 비용={res.cost.model_dump()} "
          f"마지막 장소 떠날 시각={res.leave_last_place_by:%H:%M} 알림={res.return_alert_at:%H:%M}")
    for t in res.timeline:
        what = names.get(t.place_id) if t.kind == "STAY" else f"{t.mode} {t.from_id[:12]}→{t.to_id[:12]}"
        print(f"  {t.start_at:%H:%M}~{t.end_at:%H:%M} {t.kind} {what}")
    for f in res.failures:
        print(f"  실패 {f.rule}/{f.fix_hint}: {f.message_ko}")
    for n in data.notes:
        print("  메모:", n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
