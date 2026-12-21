"""예시 코스 넣기: db/seed/example_courses.json → example_courses 테이블 (B7 대체 코스·few-shot·홀드아웃).

    .venv\\Scripts\\python -m scripts.ingest.example_courses            (검증만, DB에 안 씀)
    .venv\\Scripts\\python -m scripts.ingest.example_courses --apply    (검증 결과와 함께 DB에 씀)

- 장소는 (region, name)으로 적는다. place_id는 DB마다 달라서 넣을 때 바꾼다. 검증완료 장소가 아니면 넣지 않는다.
- 코스마다 check 조건(날짜·출발·귀가·예산)으로 B5 검증 엔진을 돌리고, 통과하면 fallback_ready=true.
  결과(ValidationResult)와 조건은 last_validation에 남긴다. 이동 시간은 B6 app.transit (거리 추정).
- code 기준 upsert라 몇 번 돌려도 같다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "apps" / "api"))
SEED = REPO / "db" / "seed" / "example_courses.json"


def load_courses(path: Path = SEED) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["courses"]


def resolve_stops(course: dict, places: list) -> tuple[list[dict], list[str]]:
    """이름 → [{seq, place_id, stay_min}] (schema_draft 7). 못 찾았거나 검증완료가 아니면 문제 목록에."""
    by_key = {(p.region, p.name): p for p in places}
    stops, problems = [], []
    for i, s in enumerate(course["stops"], start=1):
        p = by_key.get((course["region"], s["name"]))
        if p is None:
            problems.append(f"{s['name']}: 장소 풀에 없음")
        elif p.status != "검증완료":
            problems.append(f"{s['name']}: 검증완료 아님({p.status})")
        else:
            stops.append({"seq": i, "place_id": p.id, "stay_min": s["stay_min"]})
    return stops, problems


def check_request(course: dict):
    from agent_io import GenerateRequest
    from app.clock import KST

    c = course["check"]
    d = date.fromisoformat(c["date"])

    def at(hm: str) -> datetime:
        h, m = map(int, hm.split(":"))
        return datetime(d.year, d.month, d.day, h, m, tzinfo=KST)

    party = course.get("party_size") or 2
    return GenerateRequest(
        male_count=party - party // 2,
        female_count=party // 2,
        budget_per_person=c["budget_per_person"],
        trip_date=d,
        depart_after=at(c["depart"]),
        return_by=at(c["return_by"]),
        intensity="NORMAL",
        reveal_mode="FULL",
    )


def validate_course(course: dict, stops: list[dict], repo, travel):
    from agent_io import PlanDraft, PlanStop
    from app.validator import load_validation_data, validate

    plan = PlanDraft(
        region=course["region"],
        title=course["title"],
        stops=[PlanStop(place_id=s["place_id"], stay_min=s["stay_min"]) for s in stops],
    )
    request = check_request(course)
    return validate(plan, load_validation_data(repo, request, course["region"], travel)), request


def upsert(conn, course: dict, stops: list[dict], result, request) -> None:
    from psycopg.types.json import Jsonb

    last = {
        "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conditions": json.loads(request.model_dump_json()),
        "result": json.loads(result.model_dump_json()),
    }
    conn.execute(
        """insert into example_courses (code, title, region, author, stops, depart_note, return_note,
                                        budget_per_person, party_size, last_validation, fallback_ready, source_url)
           values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           on conflict (code) do update set title = excluded.title, region = excluded.region,
             author = excluded.author, stops = excluded.stops, depart_note = excluded.depart_note,
             return_note = excluded.return_note, budget_per_person = excluded.budget_per_person,
             party_size = excluded.party_size, last_validation = excluded.last_validation,
             fallback_ready = excluded.fallback_ready, source_url = excluded.source_url, updated_at = now()""",
        [course["code"], course["title"], course["region"], course.get("author"), Jsonb(stops),
         course.get("depart_note"), course.get("return_note"), course.get("budget_per_person"),
         course.get("party_size"), Jsonb(last), result.passed, course.get("source_url")],
    )


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv(REPO / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="example_courses에 쓴다")
    ap.add_argument("--seed", type=Path, default=SEED)
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if not os.getenv("DATABASE_URL"):
        print("DATABASE_URL이 없습니다.", file=sys.stderr)
        return 2
    try:
        from app.transit import build_travel_service
    except ImportError:
        print("app.transit(B6)이 없어 검증할 수 없습니다. B6 머지 뒤 다시 돌리세요.", file=sys.stderr)
        return 2

    from app.db import connect
    from app.repo import PgPlaceRepo

    repo = PgPlaceRepo()
    places = repo.places(verified_only=False)
    names = {p.id: p.name for p in places}
    travel = build_travel_service(repo)
    results = []
    for course in load_courses(args.seed):
        stops, problems = resolve_stops(course, places)
        if problems:
            print(f"{course['code']} 건너뜀: {'; '.join(problems)}")
            continue
        result, request = validate_course(course, stops, repo, travel)
        results.append((course, stops, result, request))
        c = course["check"]
        print(f"{course['code']} {course['region']} '{course['title']}' {c['date']} {c['depart']}~{c['return_by']} "
              f"1인 {c['budget_per_person']}원 → 통과={result.passed} 비용 {result.cost.total}원"
              f"{'(추정 포함)' if result.cost.is_estimate else ''} 마지막 장소 떠날 시각 {result.leave_last_place_by:%H:%M}")
        for t in result.timeline:
            if t.kind == "STAY":
                print(f"    {t.start_at:%H:%M}~{t.end_at:%H:%M} {names[t.place_id]}")
        for f in result.failures:
            print(f"    실패 {f.rule}: {f.message_ko}")
    if args.apply:
        with connect() as conn:
            for course, stops, result, request in results:
                upsert(conn, course, stops, result, request)
            conn.commit()
        print(f"DB 반영 {len(results)}개 (fallback_ready {sum(r[2].passed for r in results)}개)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
