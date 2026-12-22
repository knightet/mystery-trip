r"""지역마다 코스 3개가 나오는지 점검한다 — 실제 DB를 읽기만 한다 (pytest와 따로).

    .venv\Scripts\python scripts\check_regions.py [--date 2026-12-23] [--budget 30000]

- DATABASE_URL은 저장소 루트 .env에서 읽는다. 주소·키는 출력하지 않는다.
- DEMO_REGION은 무시하고 켜진 지역(config/regions.json)을 하나씩 따로 본다.
- 코스는 임시 조합기(stub_planner)로 만든다: LLM·TMAP을 부르지 않고 generations에 기록하지 않는다.
  실제 AI 결과와 같지는 않지만, 데이터(장소·운영시간·교통편)만으로 3개가 나오는지는 알 수 있다.
- 마지막 줄은 DEMO_REGION 없이 seed 여러 개로 돌렸을 때 카드가 어느 지역에서 나오는지다.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "apps" / "api"))


def route_text(r) -> str:
    if r is None:
        return "없음"
    mins = f"{r.minutes}분" if r.minutes is not None else "시간?"
    last = f" 막{r.last_departure:%H:%M}" if r.last_departure else ""
    return f"{r.mode} {r.from_terminal}→{r.to_terminal} {mins}{last}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="2026-12-23")
    ap.add_argument("--budget", type=int, default=30000)
    ap.add_argument("--start", default="09:30")
    ap.add_argument("--end", default="20:00")
    ap.add_argument("--seeds", type=int, default=20, help="DEMO_REGION 없이 돌려 볼 seed 수")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.ERROR)
    for k in ("DEMO_REGION", "TMAP_APP_KEY", "LLM_MODEL", "LLM_API_KEY"):
        os.environ.pop(k, None)

    from agent_io import GenerateRequest
    from app import config
    from app.candidates import FOOD, list_candidates, region_ready, usable
    from app.db import database_url
    from app.errors import ApiError
    from app.repo.examples import PgExampleRepo
    from app.repo.places import get_place_repo
    from app.services.generate import GenerateDeps, MemoryGenerationStore, generate
    from app.services.stub_planner import stub_generate_courses
    from app.services.tools import snapshot
    from app.transit import build_travel_service
    from app.validator.loader import IN, OUT, pick_route

    if not database_url():
        print("DATABASE_URL이 없다. 저장소 루트 .env에 넣고 다시 실행하라.")
        return 1
    for k in ("DEMO_REGION", "TMAP_APP_KEY", "LLM_MODEL", "LLM_API_KEY"):  # .env에서 다시 들어온 값
        os.environ.pop(k, None)

    snap = snapshot(get_place_repo())
    rules = config.rules()
    travel = build_travel_service(snap)
    pg_examples = PgExampleRepo()
    cache: dict[str, list] = {}

    class Examples:
        def ready(self, region):
            if region not in cache:
                cache[region] = pg_examples.ready(region)
            return cache[region]

    def request(seed: int) -> GenerateRequest:
        return GenerateRequest(
            male_count=1, female_count=1, budget_per_person=args.budget,
            trip_date=date.fromisoformat(args.date),
            depart_after=datetime.fromisoformat(f"{args.date}T{args.start}:00+09:00"),
            return_by=datetime.fromisoformat(f"{args.date}T{args.end}:00+09:00"),
            intensity="NORMAL", reveal_mode="FULL", seed=seed)

    def run(seed: int) -> dict:
        deps = GenerateDeps(conn=snap, examples=Examples(), store=MemoryGenerationStore(),
                            pipeline=stub_generate_courses, pipeline_name="stub", travel=travel)
        return generate(request(seed), deps)

    print(f"# 지역 점검 {args.date} {args.start}~{args.end} 1인 {args.budget:,}원 (임시 조합기)\n")
    cols = ["지역", "검증완료", "맛집", "좌표·머무는 시간 없음", "가는 편", "오는 편", "기준",
            "그날 후보", "예시 코스", "코스 3개", "후보에서 뺀 이유"]
    print("| " + " | ".join(cols) + " |")
    print("|" + "---|" * len(cols))
    for region in config.enabled_regions():
        ver = snap.places(region=region, verified_only=True)
        ok = [p for p in ver if usable(p)]
        food = [p for p in ok if FOOD in p.categories]
        routes = snap.transit_routes(region)
        ready = region_ready(ver, rules)
        cands = list_candidates(request(1), snap, region=region)
        why = Counter(e["reason"] for e in cands.excluded)
        gen = "-"
        if ready:
            os.environ["DEMO_REGION"] = region
            try:
                out = run(1)
                gen = "통과" + (" (예시 코스로 채움)" if out["fallback"] else "")
            except ApiError as e:
                gen = f"실패 {e.code} {e.detail}".strip()
            finally:
                os.environ.pop("DEMO_REGION", None)
        mark = "O" if ready else (f"X (검증완료 {rules['region_min_verified']}·맛집 {rules['region_min_food']} 미달)")
        reasons = "; ".join(f"{k} {v}" for k, v in why.items()) or "-"
        print(f"| {region} | {len(ver)} | {len(food)} | {len(ver) - len(ok)} | "
              f"{route_text(pick_route(routes, OUT))} | {route_text(pick_route(routes, IN))} | {mark} | "
              f"{len(cands.candidates)} | {len(Examples().ready(region))} | {gen} | {reasons} |")

    cards, fails = Counter(), []
    for seed in range(args.seeds):
        try:
            for c in run(seed)["cards"]:
                cards[c.get("region")] += 1
        except ApiError as e:
            fails.append((seed, e.code))
    print(f"\nDEMO_REGION 없이 seed 0~{args.seeds - 1}: 카드 지역 {dict(cards.most_common())}, 실패 {fails or '없음'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
