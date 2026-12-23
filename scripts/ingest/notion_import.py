"""노션 내보내기(data/raw/notion_*_v0.json) → Supabase 테이블 (B3).

    .venv\\Scripts\\python -m scripts.ingest.notion_import --dry-run
    .venv\\Scripts\\python -m scripts.ingest.notion_import --region 대전
    .venv\\Scripts\\python -m scripts.ingest.notion_import            (DATABASE_URL 필요)

- 읽기만 하는 원본: 노션 📍 장소 풀, 🏷 장소 테마 재분류, 🚌 교통편 (노션은 고치지 않는다).
- (name, region) 기준 upsert. 다시 돌려도 중복이 생기지 않는다. 장소의 운영시간·휴무·미션 행은
  지우고 다시 넣는다. 좌표·카카오 id(B4가 채움)는 덮어쓰지 않는다.
- 카테고리는 재분류 DB의 '큰 테마'만 쓴다. 3개 이상이면 앞 2개만 넣고 categories_cut.csv에 남긴다.
- 운영시간·휴무를 못 나눈 것은 out/parse_failures.csv (docs/sample_strings.md 1-1).
- 노션 '지도 링크'·카카오 값은 가져오지 않는다. 좌표는 '위도, 경도' 글이 있을 때만 (coord_source=manual).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from pathlib import Path

from scripts.ingest.hours_parser import parse_place

REPO = Path(__file__).resolve().parents[2]
RAW = REPO / "data" / "raw"
OUT = Path(__file__).resolve().parent / "out"
CONFIG = REPO / "packages" / "contracts" / "config"

STATUS = {"검증 완료": "검증완료", "확인 필요": "확인필요", "조사중": "조사중", "제외": "제외"}
CONFIDENCE = {
    "TourAPI": "공식", "지자체 홈페이지": "공식", "공식 홈페이지": "공식",
    "업체 플레이스": "업체", "직접 확인": "직접확인",
    "카카오맵": "비공식", "네이버 지도": "비공식", "비공식": "비공식",
}
UNVERIFIED_MARK = "(확인 필요)"


# ---------------------------------------------------------------- 읽기
def load_json(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def jlist(v) -> list:
    if v is None or v == "":
        return []
    if isinstance(v, list):
        return v
    return json.loads(v)


def yes(v) -> bool:
    return v == "__YES__" or v is True


def lead_int(v) -> int | None:
    m = re.match(r"\s*(\d+)", str(v or ""))
    return int(m.group(1)) if m else None


def load_config_names(name: str, key: str = "name_ko") -> list[str]:
    data = json.loads((CONFIG / name).read_text(encoding="utf-8"))
    items = data if isinstance(data, list) else next(v for v in data.values() if isinstance(v, list))
    return [it[key] for it in items if it.get("enabled", True) and not it.get("start_only")]


# ---------------------------------------------------------------- 바꾸기
def parse_coords(xy) -> tuple[float, float] | None:
    if not xy:
        return None
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*", str(xy))
    if not m:
        return None
    lat, lng = float(m.group(1)), float(m.group(2))
    if not (33 <= lat <= 39 and 124 <= lng <= 132):  # 한국 범위 밖이면 위도·경도가 뒤바뀐 것
        return None
    return lat, lng


def mission_rows(p: dict) -> list[dict]:
    """노션 '미션 재료'·'정답' → place_missions. 유형 칸이 노션에 없어 글로 추정한다 (보고서 참고)."""
    text = (p.get("mis") or "").strip()
    if not text:
        return []
    src = None
    m = re.search(r"\[출처:\s*(\S+?)\]", text)
    if m:
        src = m.group(1)
        text = (text[: m.start()] + text[m.end():]).strip()
    ans = (p.get("ans") or "").strip()
    if ans:
        mtype = "퀴즈"
    elif re.search(r"사진|인증샷|찍", text):
        mtype = "사진"
    else:
        mtype = "찾기"
    answers = None
    verified = False
    if ans:
        verified = UNVERIFIED_MARK not in ans
        answers = [a.strip() for a in ans.replace(UNVERIFIED_MARK, "").split("/") if a.strip()]
    return [{
        "mission_type": mtype, "prompt": text, "accepted_answers": answers,
        "answer_verified": verified, "source_url": src or (p.get("src") if ans else None),
        "checked_at": p.get("chk"),
    }]


def build(places: list[dict], themes: list[dict], regions: list[str], categories: list[str],
          only_region: str | None = None):
    by_url: dict[str, dict] = {}
    for t in themes:
        for u in jlist(t.get("pool")):
            by_url[u] = t
    out, failures, cuts = [], [], []
    for p in places:
        name, region = p["name"].strip(), p["r"]
        if region not in regions or (only_region and region != only_region):
            continue
        theme = by_url.get(p["u"])
        cats = [c for c in jlist(theme.get("cats")) if c in categories] if theme else []
        if not cats:
            failures.append({"place_name": name, "region": region, "column": "카테고리",
                             "raw": "", "reason": "재분류 DB에 행·큰 테마 없음 → 넣지 않음", "partial": False})
            continue
        if len(cats) > 2:
            cuts.append({"place_name": name, "region": region, "kept": "·".join(cats[:2]),
                         "cut": "·".join(cats[2:])})
        notion_status = STATUS.get(p.get("st") or "", "조사중")
        coords = parse_coords(p.get("xy"))
        if p.get("xy") and not coords:
            failures.append({"place_name": name, "region": region, "column": "좌표", "raw": p["xy"],
                             "reason": "'위도, 경도' 형식 아님 → coords_review", "partial": True})
        status = notion_status
        if notion_status == "검증완료" and not coords:
            status = "확인필요"  # 좌표 없는 검증완료는 B4가 좌표를 채운 뒤 올린다 (schema_draft 1-1)

        parsed = parse_place(p.get("hours"), p.get("last"), jlist(p.get("off")))
        for col, reason in parsed.issues:
            failures.append({"place_name": name, "region": region, "column": col,
                             "raw": p.get("hours") or "", "reason": reason, "partial": not parsed.failed})
        notes = [f"{c}: {r}" for c, r in parsed.issues] if parsed.partial else []

        place = {
            "name": name, "region": region, "categories": cats[:2],
            "hidden_level": lead_int(p.get("hid")), "indoor": yes(p.get("ind")),
            "local_shop": yes(p.get("loc")), "stay_min": p.get("stay"), "fee_adult": p.get("fee"),
            "lat": coords[0] if coords else None, "lng": coords[1] if coords else None,
            "coord_source": "manual" if coords else None,
            "nearest_stop": p.get("stop"), "tag_material": p.get("hint"), "story": p.get("story"),
            "sub_tags": jlist(theme.get("tags")) or None, "companions": jlist(theme.get("comp")) or None,
            "activity_level": lead_int(theme.get("act")), "time_slots": jlist(theme.get("slots")) or None,
            "weather_sensitive": yes(theme.get("wx")) if theme.get("wx") else None,
            "reservation": theme.get("rsv"),
            "open_all_year": parsed.open_all_year, "status": status, "notion_status": notion_status,
            "confidence": CONFIDENCE.get(p.get("conf") or ""), "source_url": p.get("src"),
            "checked_at": p.get("chk"), "note": "; ".join(notes) or None, "notion_url": p.get("u"),
        }
        meta = {"source_url": p.get("src"), "checked_at": p.get("chk")}
        hours = [] if parsed.failed else [
            {**h, "raw_text": p.get("hours"), **meta} for h in parsed.place_hours]
        closures = [] if parsed.failed else [
            {**c, "raw_text": p.get("hours"), **meta}
            for c in parsed.closure_rules]
        out.append({"place": place, "hours": hours, "closures": closures, "missions": mission_rows(p)})
    return out, failures, cuts


def time_next_day(v) -> tuple[str | None, bool]:
    """첫 'HH:MM'만 쓴다. 24시 넘는 값(24:35)은 00:35 + 다음 날 표시. 나머지 글은 note로."""
    m = re.search(r"(\d{1,2}):(\d{2})", str(v or ""))
    if not m:
        return None, False
    h, m = int(m.group(1)), int(m.group(2))
    return (f"{h - 24:02d}:{m:02d}", True) if h >= 24 else (f"{h:02d}:{m:02d}", False)


def build_transit(rows: list[dict], regions: list[str], only_region: str | None = None) -> list[dict]:
    out = []
    for t in rows:
        if t["r"] not in regions or (only_region and t["r"] != only_region):
            continue
        parts = re.split(r"\s*[→↔]\s*", t.get("seg") or "", maxsplit=1)
        frm, to = (parts + [""])[:2]
        last, nxt = time_next_day(t.get("last"))
        first, _ = time_next_day(t.get("first"))
        out.append({
            "region": t["r"], "direction": t["dir"], "mode": t["mode"],
            "from_terminal": frm.strip(), "to_terminal": to.strip(), "minutes": t.get("min"),
            "fare": t.get("fare"), "fare_is_estimate": False, "first_departure": first,
            "last_departure": last, "last_departure_next_day": nxt,
            "daily_count": int(dm.group(1)) if (dm := re.search(r"하루\s*(\d+)회", t.get("headway") or ""))
            else None,
            "headway_note": t.get("headway"), "booking_recommended": yes(t.get("book")),
            "booking_note": None, "source_url": t.get("src"), "checked_at": t.get("chk"),
            "note": "; ".join(x for x in [t.get("note"),
                                          f"첫차 원문: {t['first']}" if t.get("first") and len(str(t["first"])) > 5 else None,
                                          f"막차 원문: {t['last']}" if t.get("last") and len(str(t["last"])) > 5 else None,
                                          "시간표 모음 사이트 값 — 터미널 공식 예매 사이트로 재확인 필요"
                                          if "asamaru" in (t.get("src") or "") else None] if x) or None,
        })
    # 오는 편 요금 빈칸 → 같은 지역·같은 수단의 가는 편 요금으로 채우고 표시 (카드 비용 = 왕복)
    for r in out:
        if r["direction"] == "오는 편" and r["fare"] is None:
            go = next((g for g in out if g["region"] == r["region"] and g["direction"] == "가는 편"
                       and g["mode"] == r["mode"] and g["fare"] is not None), None)
            if go:
                r["fare"], r["fare_is_estimate"] = go["fare"], True
    return out


# ---------------------------------------------------------------- 쓰기
PLACE_COLS = [
    "name", "region", "categories", "hidden_level", "indoor", "local_shop", "stay_min", "fee_adult",
    "nearest_stop", "tag_material", "story", "sub_tags", "companions", "activity_level", "time_slots",
    "weather_sensitive", "reservation", "open_all_year", "notion_status", "confidence", "source_url",
    "checked_at", "note", "notion_url",
]
HOUR_COLS = ["season", "months", "weekdays", "includes_holidays", "always_open", "open_time", "close_time",
             "last_entry", "last_entry_offset_min", "area", "raw_text", "note", "source_url", "checked_at"]
RULE_COLS = ["rule_type", "weekday", "nth_week", "month", "month_days", "holiday_names", "holiday_scope",
             "except_weekdays", "start_date", "end_date", "shift_if_holiday", "area", "raw_text", "note",
             "source_url", "checked_at"]
MISSION_COLS = ["mission_type", "prompt", "accepted_answers", "answer_verified", "source_url", "checked_at"]
TRANSIT_COLS = ["region", "direction", "mode", "from_terminal", "to_terminal", "minutes", "fare",
                "fare_is_estimate", "first_departure", "last_departure", "last_departure_next_day",
                "daily_count", "headway_note", "booking_recommended", "booking_note", "source_url",
                "checked_at", "note"]


# note에서 다시 가져와도 지킬 줄: 다른 스크립트가 붙인 출처 (tourapi_coords·tourapi_overview)
KEEP_NOTE_PREFIXES = ("좌표 출처:", "이야기 출처:")


def place_update_sql() -> str:
    """on conflict update 절. 노션 칸이 비어 있으면 DB에 이미 채운 재료(TourAPI 개요 등)를 지키고,
    note는 노션 값 + 기존 note의 출처 줄을 합친다 (12/21 재가져오기에서 story·출처가 지워진 일 때문)."""
    keep = {"story", "tag_material"}
    pattern = "^(" + "|".join(KEEP_NOTE_PREFIXES) + ")"
    kept_note = ("(select string_agg(s, '; ') from unnest(string_to_array(places.note, '; ')) as s "
                 f"where s ~ '{pattern}')")
    parts = []
    for c in PLACE_COLS:
        if c in keep:
            parts.append(f"{c} = coalesce(excluded.{c}, places.{c})")
        elif c == "note":
            parts.append(f"note = nullif(concat_ws('; ', excluded.note, {kept_note}), '')")
        else:
            parts.append(f"{c} = excluded.{c}")
    return ", ".join(parts)


def write_db(records: list[dict], transit: list[dict], dsn: str) -> dict:
    import psycopg  # 실제 DB에 쓸 때만 필요

    counts = {"places": 0, "place_hours": 0, "closure_rules": 0, "place_missions": 0, "transit_routes": 0}
    cols = PLACE_COLS + ["lat", "lng", "coord_source", "status"]
    update = place_update_sql()
    # 좌표는 이미 있는 값(B4)을 지키고, 상태는 좌표가 있을 때만 검증완료로 둔다
    place_sql = f"""
        insert into places ({", ".join(cols)}) values ({", ".join("%s" for _ in cols)})
        on conflict (name, region) do update set {update},
          lat = coalesce(places.lat, excluded.lat),
          lng = coalesce(places.lng, excluded.lng),
          coord_source = coalesce(places.coord_source, excluded.coord_source),
          status = case when excluded.notion_status = '검증완료'
                         and coalesce(places.lat, excluded.lat) is not null then '검증완료'
                        when places.status = '제외' then '제외'
                        else excluded.status end
        returning id"""
    # 원격 풀러에서 왕복을 줄이려고 executemany(파이프라인)로 묶어 보낸다
    with psycopg.connect(dsn, prepare_threshold=None) as conn, conn.cursor() as cur:
        cur.executemany(place_sql, [[rec["place"][c] for c in cols] for rec in records], returning=True)
        pids = []
        while True:
            pids.append(cur.fetchone()[0])
            if not cur.nextset():
                break
        counts["places"] = len(pids)
        for table, key_, rcols in (("place_hours", "hours", HOUR_COLS),
                                   ("closure_rules", "closures", RULE_COLS),
                                   ("place_missions", "missions", MISSION_COLS)):
            cur.execute(f"delete from {table} where place_id = any(%s)", [pids])
            rows = [[pid] + [r.get(c) for c in rcols] for pid, rec in zip(pids, records, strict=True)
                    for r in rec[key_]]
            if rows:
                cur.executemany(
                    f"insert into {table} (place_id, {', '.join(rcols)}) "
                    f"values (%s, {', '.join('%s' for _ in rcols)})",
                    rows,
                )
            counts[table] = len(rows)
        key = ["region", "direction", "mode", "from_terminal", "to_terminal"]
        tupd = ", ".join(f"{c} = excluded.{c}" for c in TRANSIT_COLS if c not in key)
        if transit:
            cur.executemany(
                f"insert into transit_routes ({', '.join(TRANSIT_COLS)}) "
                f"values ({', '.join('%s' for _ in TRANSIT_COLS)}) "
                f"on conflict ({', '.join(key)}) do update set {tupd}",
                [[t[c] for c in TRANSIT_COLS] for t in transit],
            )
        counts["transit_routes"] = len(transit)
        conn.commit()
    return counts


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--region", help="한 지역만 (예: 대전)")
    ap.add_argument("--dry-run", action="store_true", help="DB에 쓰지 않고 out/에 결과만 남김")
    ap.add_argument("--places", type=Path, default=RAW / "notion_places_v0.json")
    ap.add_argument("--themes", type=Path, default=RAW / "notion_themes_v0.json")
    ap.add_argument("--transit", type=Path, default=RAW / "notion_transit_v0.json")
    ap.add_argument("--extra-regions", default="",
                    help="regions.json에 아직 없는 v1 지역도 넣는다 (쉼표로, 예: 논산,금산,옥천). "
                         "DB에는 0002 마이그레이션이 있어야 하고, 앱에 켜지는 건 regions.json [contract] 머지 후")
    args = ap.parse_args(argv)

    regions = load_config_names("regions.json")
    extra = [r.strip() for r in args.extra_regions.split(",") if r.strip() and r.strip() not in regions]
    if extra:
        print(f"regions.json 밖 지역도 넣음: {', '.join(extra)} (앱에는 아직 안 보임)")
        regions = regions + extra
    categories = load_config_names("categories.json")
    if args.region and args.region not in regions:
        print(f"모르는 지역: {args.region} (config/regions.json: {', '.join(regions)})", file=sys.stderr)
        return 2

    records, failures, cuts = build(load_json(args.places), load_json(args.themes), regions, categories,
                                    args.region)
    transit = build_transit(load_json(args.transit), regions, args.region)

    write_csv(OUT / "parse_failures.csv", failures, ["place_name", "region", "column", "raw", "reason", "partial"])
    write_csv(OUT / "categories_cut.csv", cuts, ["place_name", "region", "kept", "cut"])
    (OUT / "import_preview.json").write_text(
        json.dumps({"places": records, "transit_routes": transit}, ensure_ascii=False, indent=1, default=str),
        encoding="utf-8")

    n_h = sum(len(r["hours"]) for r in records)
    n_c = sum(len(r["closures"]) for r in records)
    n_m = sum(len(r["missions"]) for r in records)
    print(f"장소 {len(records)} / 운영시간 {n_h} / 휴무 {n_c} / 미션 {n_m} / 교통 {len(transit)}")
    print(f"parse_failures {len(failures)}행 (통째 실패 {sum(1 for f in failures if not f['partial'])}),"
          f" 카테고리 잘림 {len(cuts)}곳 → {OUT}")
    if args.dry_run:
        return 0
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        from dotenv import load_dotenv

        load_dotenv(REPO / ".env")
        dsn = os.getenv("DATABASE_URL")
    if not dsn:
        print("DATABASE_URL이 없습니다. .env에 넣거나 --dry-run으로 돌리세요.", file=sys.stderr)
        return 2
    print("DB 반영:", write_db(records, transit, dsn))
    # 위에서 지운 미션 중 노션 밖에서 보강한 것(data/place_missions_extra.csv)을 다시 넣는다
    from scripts.ingest import missions_extra

    if missions_extra.EXTRA.exists():
        print("보강 미션 다시 넣음:", missions_extra.apply_db(missions_extra.load_rows(), dsn))
    return 0


if __name__ == "__main__":
    sys.exit(main())
