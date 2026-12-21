"""데모 코스 점검 (B11): 확인일 7일 이내인지, 12/25·12/31·1/1에 쉬는지, 검증을 통과하는지, 하차 정류장 메모.

    .venv\\Scripts\\python -m scripts.ingest.demo_check
    .venv\\Scripts\\python -m scripts.ingest.demo_check --on 2026-12-24 --demo-date 2026-12-23 --all-stops

- 데모 코스는 db/seed/example_courses.json에서 "demo" 키가 있는 코스다 (D1, D2). 안건 9 기본안 '대전 D1만'.
- DB(.env의 DATABASE_URL)를 읽기만 한다. 결과는 표준 출력과 scripts/ingest/out/demo_check.md.
- 확인일은 장소·운영시간·휴무 행의 checked_at 중 가장 오래된 값이다. 7일 기준은 demo-submission 스킬
  ("확인일 7일 이내")과 docs/sample_strings.md의 재확인 기준이다 (검증 규칙 숫자가 아니라 데이터 점검 기준).
- 휴무 판단은 서버와 같은 app.opening.day_status를 쓴다. 검증은 B5 검증 엔진(scripts.ingest.example_courses).
- 하차 정류장(nearest_stop)은 앱 도착 화면에 그대로 나온다. 출처 주소·'확인 필요' 같은 메모가 섞인 곳을 고를 목록으로 낸다.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "apps" / "api"))
OUT = REPO / "scripts" / "ingest" / "out"

MAX_AGE_DAYS = 7  # demo-submission 스킬 "확인일 7일 이내"
CHECK_DAYS = ((12, 25), (12, 31), (1, 1))  # 데모 기간 앞뒤로 쉬는 곳이 많은 날

_SOURCE = re.compile(r"\s*\((?:출처|source)\s*[:：][^)]*\)", re.I)  # (출처: https://...)
_URL = re.compile(r"\s*https?://\S+")
_NOTES = {
    "출처·링크": re.compile(r"출처|https?://"),
    "확인 필요 메모": re.compile(r"확인 필요|미확인"),
    "노선 번호 없음": re.compile(r"노선 번호|미기재"),
    "추정 메모": re.compile(r"추정"),
    "택시 권장": re.compile(r"택시"),
}


# ---------------------------------------------------------------- 순수 함수 (테스트 대상)
def demo_courses(courses: list[dict]) -> list[dict]:
    return [c for c in courses if c.get("demo")]


def check_dates(on: date) -> list[date]:
    """on 이후(포함) 처음 오는 12/25·12/31·1/1."""
    out = []
    for m, d in CHECK_DAYS:
        x = date(on.year, m, d)
        out.append(x if x >= on else date(on.year + 1, m, d))
    return sorted(out)


def next_monday(on: date) -> date:
    """on이 월요일이면 그날, 아니면 다음 월요일."""
    return on + timedelta(days=(8 - on.isoweekday()) % 7)


def stop_issues(text: str | None) -> list[str]:
    if not text:
        return ["비어 있음"]
    return [label for label, pat in _NOTES.items() if pat.search(text)]


def mission_notes(place) -> int:
    """앱에 나가는 미션 중 글(prompt)에 출처 주소가 섞인 수. 정답 확인 전 퀴즈는 서버가 쓰지 않아 세지 않는다 (B9)."""
    return sum(1 for m in place.missions
               if not (m.mission_type == "퀴즈" and not m.answer_verified)
               and _NOTES["출처·링크"].search(m.prompt or ""))


def suggest_stop(text: str | None) -> str | None:
    """출처 주소만 빼면 되는 경우 고친 글. 사람이 조사해야 하면(확인 필요·노선 번호 없음 등) None."""
    if stop_issues(text) != ["출처·링크"]:
        return None
    s = _URL.sub("", _SOURCE.sub("", text)).strip().rstrip(",;")
    return None if stop_issues(s) else s


def open_label(place, d: date, cal, rules: dict) -> str:
    from app.opening import day_status

    st = day_status(place, d, cal, rules)
    if st.is_open:
        return "엶"
    return "쉼" if st.reason == "CLOSED" else "모름"


def place_rows(course: dict, places: list, checked: dict, on: date, days: list[date], cal, rules: dict) -> list[dict]:
    by_key = {(p.region, p.name): p for p in places}
    rows = []
    for s in course["stops"]:
        p = by_key.get((course["region"], s["name"]))
        if p is None:
            rows.append({"course": course["demo"], "name": s["name"], "status": "장소 풀에 없음"})
            continue
        oldest = checked.get(p.id)
        age = (on - oldest).days if oldest else None
        rows.append({
            "course": course["demo"], "name": p.name, "status": p.status,
            "checked_at": oldest, "age": age, "fresh": age is not None and age <= MAX_AGE_DAYS,
            "days": {d: open_label(p, d, cal, rules) for d in days},
            "stop_issues": stop_issues(p.nearest_stop),
            "mission_notes": mission_notes(p),
        })
    return rows


def render(rows: list[dict], days: list[date], checks: list[str], stops: list[tuple], on: date,
           missions: list[tuple] = ()) -> str:
    head = ["코스", "장소", "상태", "확인일", f"{on:%m/%d} 기준", *[f"{d:%m/%d}({'월화수목금토일'[d.weekday()]})"
                                                             for d in days], "하차 정류장", "미션 글"]
    lines = [f"# 데모 코스 점검 ({on.isoformat()} 기준)", "", "## 장소", "",
             "| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for r in rows:
        if "days" not in r:
            lines.append(f"| {r['course']} | {r['name']} | {r['status']} |" + " |" * (len(head) - 3))
            continue
        fresh = "-" if r["age"] is None else (f"{r['age']}일 전 ✅" if r["fresh"] else f"{r['age']}일 전 ⚠️ 다시 확인")
        cells = [r["course"], r["name"], r["status"], str(r["checked_at"] or "없음"), fresh,
                 *[r["days"][d] for d in days], ", ".join(r["stop_issues"]) or "OK",
                 f"출처 섞임 {r['mission_notes']}개" if r["mission_notes"] else "OK"]
        lines.append("| " + " | ".join(cells) + " |")
    lines += ["", "## 검증 (B5 검증 엔진)", "", *checks]
    if stops:
        lines += ["", "## 하차 정류장 정리 대상 (앱 도착 화면에 그대로 나옴)", "",
                  "| 지역 | 장소 | 문제 | 지금 글 | 제안 (출처만 빼면 될 때) |", "|---|---|---|---|---|"]
        for region, name, text, issues, sug in stops:
            lines.append(f"| {region} | {name} | {', '.join(issues)} | {text} | {sug or '사람이 정류장 조사'} |")
    if missions:
        lines += ["", "## 미션 글에 출처가 섞인 장소 (앱 미션 화면에 그대로 나옴)", "",
                  "| 지역 | 장소 | 미션 수 |", "|---|---|---|"]
        lines += [f"| {region} | {name} | {n} |" for region, name, n in missions]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- DB 읽기
def load_checked(conn, ids: list[str]) -> dict:
    rows = conn.execute(
        """select p.id::text as id, p.checked_at,
                  (select min(h.checked_at) from place_hours h where h.place_id = p.id) as h,
                  (select min(r.checked_at) from closure_rules r where r.place_id = p.id) as c
             from places p where p.id = any(%s::uuid[])""", [ids]).fetchall()
    return {r["id"]: min((x for x in (r["checked_at"], r["h"], r["c"]) if x), default=None) for r in rows}


def course_check(ex, course: dict, places: list, repo, travel, d: date) -> list[str]:
    stops, problems = ex.resolve_stops(course, places)
    if problems:
        return [f"- {course['demo']} {d}: 건너뜀 — {'; '.join(problems)}"]
    c = {**course, "check": {**course["check"], "date": d.isoformat()}}
    result, _ = ex.validate_course(c, stops, repo, travel)
    head = (f"- {course['demo']} '{course['title']}' {d}({'월화수목금토일'[d.weekday()]}) "
            f"{c['check']['depart']}~{c['check']['return_by']} → {'통과' if result.passed else '실패'}")
    return [head, *[f"  - {f.rule}: {f.message_ko}" for f in result.failures]]


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv(REPO / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("--on", type=date.fromisoformat, help="이 날짜 기준으로 확인일을 센다 (기본: now_kst)")
    ap.add_argument("--demo-date", type=date.fromisoformat, help="데모 날짜 (기본: DEMO_DATE 또는 --on)")
    ap.add_argument("--monday", type=date.fromisoformat, help="검증 장면용 월요일 (기본: 다음 월요일)")
    ap.add_argument("--all-stops", action="store_true", help="검증완료 전체의 하차 정류장 정리 대상")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if not os.getenv("DATABASE_URL"):
        print("DATABASE_URL이 없습니다.", file=sys.stderr)
        return 2

    from app import config
    from app.clock import now_kst
    from app.db import connect
    from app.opening import HolidayCalendar
    from app.repo import PgPlaceRepo
    from app.transit import build_travel_service

    from scripts.ingest import example_courses as ex

    on = args.on or now_kst().date()
    demo_day = args.demo_date or (date.fromisoformat(os.environ["DEMO_DATE"]) if os.getenv("DEMO_DATE") else on)
    monday = args.monday or next_monday(on)
    days = sorted({demo_day, monday, *check_dates(on)})

    repo = PgPlaceRepo()
    places = repo.places(verified_only=False)
    cal, rules = HolidayCalendar(repo.holidays()), config.rules()
    travel = build_travel_service(repo)
    courses = demo_courses(ex.load_courses())
    by_key = {(p.region, p.name): p for p in places}
    ids = [by_key[(c["region"], s["name"])].id for c in courses for s in c["stops"] if (c["region"], s["name"]) in by_key]
    with connect() as conn:
        checked = load_checked(conn, ids)

    rows = [r for c in courses for r in place_rows(c, places, checked, on, days, cal, rules)]
    checks = [line for c in courses for d in sorted({demo_day, monday})
              for line in course_check(ex, c, places, repo, travel, d)]
    targets = [p for p in places if p.status == "검증완료"] if args.all_stops else [by_key[k] for k in dict.fromkeys(
        (c["region"], s["name"]) for c in courses for s in c["stops"]) if k in by_key]
    stops = [(p.region, p.name, p.nearest_stop or "", stop_issues(p.nearest_stop), suggest_stop(p.nearest_stop))
             for p in sorted(targets, key=lambda p: (p.region, p.name)) if stop_issues(p.nearest_stop)]
    missions = [(p.region, p.name, mission_notes(p)) for p in sorted(targets, key=lambda p: (p.region, p.name))
                if mission_notes(p)]
    text = render(rows, days, checks, stops, on, missions)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "demo_check.md").write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
