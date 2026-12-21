"""지역별 장소 풀 점검표 (B3). place-pool 스킬 '점검' 항목.

    .venv\\Scripts\\python -m scripts.ingest.coverage_report            (out/import_preview.json 기준)
    .venv\\Scripts\\python -m scripts.ingest.coverage_report --db       (DATABASE_URL의 places 기준)

기준 숫자는 rules.json(region_min_verified, region_min_food)에서만 읽는다.
결과는 표준 출력(마크다운)과 out/coverage.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "apps" / "api"))  # app.services.bus_numbers (서버와 같은 뽑기 규칙)
OUT = Path(__file__).resolve().parent / "out"
CONFIG = REPO / "packages" / "contracts" / "config"

FOOD = "맛집·카페"


def load_rules() -> dict:
    return json.loads((CONFIG / "rules.json").read_text(encoding="utf-8"))


def load_enabled(name: str, key: str) -> list[str]:
    data = json.loads((CONFIG / name).read_text(encoding="utf-8"))[key]
    return [x["name_ko"] for x in data if x.get("enabled", True)]


def open_on_monday(rec: dict) -> bool | None:
    """월요일에 여는지. 휴무 규칙이 없으면 모름(None)."""
    p = rec["place"]
    if p["open_all_year"] is None:
        return None
    for r in rec["closures"]:
        if r["rule_type"] == "weekday" and r["weekday"] == 1 and not r.get("area"):
            return False
    hours = [h for h in rec["hours"] if not h.get("area")]
    return not (hours and all(h["weekdays"] and 1 not in h["weekdays"] for h in hours))


def summarize(records: list[dict], regions: list[str], categories: list[str], rules: dict) -> str:
    min_verified = rules["region_min_verified"]
    min_food = rules["region_min_food"]
    lines = ["# 장소 풀 점검 (coverage)", ""]
    lines.append("검증완료 = DB status 기준(좌표 있어야 함). 노션 검증 = 노션 상태가 '검증 완료'인 수 "
                 "(좌표만 채우면 검증완료로 올라감).")
    lines.append("")
    head = ["지역", "전체", "노션 검증", "검증완료", "맛집·카페(검증완료)", "덜 알려진 곳(검증완료)",
            "월요일 엶(검증완료)", "지역 켜기"]
    lines += ["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)]
    by_region = defaultdict(list)
    for rec in records:
        by_region[rec["place"]["region"]].append(rec)
    for reg in regions:
        rs = by_region.get(reg, [])
        ver = [r for r in rs if r["place"]["status"] == "검증완료"]
        nver = [r for r in rs if r["place"]["notion_status"] == "검증완료"]
        food = [r for r in ver if FOOD in r["place"]["categories"]]
        hidden = [r for r in ver if (r["place"]["hidden_level"] or 0) >= 2]
        mon = [r for r in ver if open_on_monday(r)]
        ok = len(ver) >= min_verified and len(food) >= min_food
        lines.append(f"| {reg} | {len(rs)} | {len(nver)} | {len(ver)} | {len(food)} | {len(hidden)} | "
                     f"{len(mon)} | {'켜짐' if ok else '꺼짐'} |")
    lines += ["", f"지역 켜기 기준: 검증완료 {min_verified}곳 이상 + 맛집·카페 {min_food}곳 이상 (rules.json).", ""]

    lines += ["## 노션 검증 기준 카테고리 수 (좌표를 채운 뒤 기대치)", ""]
    head = ["지역", *categories]
    lines += ["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)]
    for reg in regions:
        nver = [r for r in by_region.get(reg, []) if r["place"]["notion_status"] == "검증완료"]
        cells = [str(sum(1 for r in nver if c in r["place"]["categories"])) for c in categories]
        lines.append(f"| {reg} | " + " | ".join(cells) + " |")

    lines += ["", "## 빈칸 수 (노션 검증 장소만)", ""]
    head = ["지역", "좌표", "운영시간", "휴무 모름", "요금", "태그 재료", "미션 재료"]
    lines += ["| " + " | ".join(head) + " |", "|" + " --- |" * len(head)]
    for reg in regions:
        nver = [r for r in by_region.get(reg, []) if r["place"]["notion_status"] == "검증완료"]
        p = [r["place"] for r in nver]
        lines.append("| " + " | ".join([
            reg,
            str(sum(1 for x in p if x["lat"] is None)),
            str(sum(1 for r in nver if not r["hours"])),
            str(sum(1 for x in p if x["open_all_year"] is None)),
            str(sum(1 for x in p if x["fee_adult"] is None)),
            str(sum(1 for x in p if not x["tag_material"])),
            str(sum(1 for r in nver if not r["missions"])),
        ]) + " |")
    lines += bus_number_section(by_region, regions)
    return "\n".join(lines) + "\n"


def bus_number_section(by_region: dict, regions: list[str]) -> list[str]:
    """B9-2 ②': 열린 단계 '탈 버스 번호'를 못 뽑는 검증완료 장소 (하차 정류장 칸 글을 고치면 나온다)."""
    from app.services.bus_numbers import bus_numbers

    lines = ["", "## 버스 번호 못 뽑는 검증완료 장소 (B9-2)", "",
             "하차 정류장 칸에 'NNN번' 꼴 번호가 없거나 '확인 필요'·'미확인'·'택시 권장'이 적힌 곳. "
             "앱은 이 장소의 열린 단계에 버스 안내를 보여 주지 않는다.", ""]
    total = got = 0
    for reg in regions:
        ver = [r["place"] for r in by_region.get(reg, []) if r["place"]["status"] == "검증완료"]
        miss = [p["name"] for p in ver if not bus_numbers(p.get("nearest_stop"), p["name"])]
        total += len(ver)
        got += len(ver) - len(miss)
        lines.append(f"- {reg} {len(ver) - len(miss)}/{len(ver)}곳 뽑힘. 못 뽑음: {', '.join(miss) or '없음'}")
    lines.append(f"- 합계 {got}/{total}곳 뽑힘")
    return lines


def load_from_db(dsn: str) -> list[dict]:
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(dsn, row_factory=dict_row, prepare_threshold=None) as conn:
        places = conn.execute("select * from places").fetchall()
        hours = conn.execute("select * from place_hours").fetchall()
        rules = conn.execute("select * from closure_rules").fetchall()
        missions = conn.execute("select place_id from place_missions").fetchall()
    out = []
    for p in places:
        pid = p["id"]
        out.append({
            "place": {**p, "lat": float(p["lat"]) if p["lat"] is not None else None},
            "hours": [h for h in hours if h["place_id"] == pid],
            "closures": [r for r in rules if r["place_id"] == pid],
            "missions": [m for m in missions if m["place_id"] == pid],
        })
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", action="store_true", help="DATABASE_URL의 DB를 읽음")
    args = ap.parse_args(argv)
    if args.db:
        from dotenv import load_dotenv

        load_dotenv(REPO / ".env")
        dsn = os.getenv("DATABASE_URL")
        if not dsn:
            print("DATABASE_URL이 없습니다.", file=sys.stderr)
            return 2
        records = load_from_db(dsn)
    else:
        preview = OUT / "import_preview.json"
        if not preview.exists():
            print("먼저 notion_import --dry-run을 돌리세요.", file=sys.stderr)
            return 2
        records = json.loads(preview.read_text(encoding="utf-8"))["places"]
    text = summarize(records, load_enabled("regions.json", "regions"),
                     load_enabled("categories.json", "categories"), load_rules())
    OUT.mkdir(exist_ok=True)
    (OUT / "coverage.md").write_text(text, encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
