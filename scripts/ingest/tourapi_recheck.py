"""장소 공식 재확인 (v1 지역): contentid로 TourAPI 공통·소개 정보를 받아 좌표·출처를 공식 값으로 바꾼다.

    .venv\\Scripts\\python -m scripts.ingest.tourapi_recheck            (미리보기만, out/recheck_preview.csv)
    .venv\\Scripts\\python -m scripts.ingest.tourapi_recheck --apply    (DB에 씀)

- 대상 목록은 data/raw/tourapi_recheck_v1.csv (name,region,contentid,promote,hours_match,reason). 커밋하지 않는다.
  contentid는 노션 출처 링크(관광공사 정보 재게시 사이트 주소에 든 번호) 또는 TourAPI 키워드 검색에서 사람이 고른 값.
- 좌표: detailCommon2의 mapy(위도)·mapx(경도). 좌표가 비어 있을 때만 쓴다 (팀이 넣은 값을 지키려고).
- 출처: places.source_url이 비었거나 재게시 사이트(THIRD_PARTY)면 TourAPI 주소(키 없음)로 바꾼다.
  지자체·공식 홈페이지 출처는 그대로 둔다.
- hours_match=1: 사람이 미리보기에서 TourAPI 이용시간·휴무가 노션 값과 같다고 본 장소.
  운영시간·휴무 행(place_hours·closure_rules)의 출처도 같은 규칙으로 바꾼다. 0이면 운영시간 출처는 그대로.
- 노션 '검증 완료'였던 장소는 좌표가 생기면 검증완료로 올린다 (tourapi_coords와 같은 규칙).
- promote=1: 상태를 검증완료로 올린다 (좌표가 있을 때만). 노션 '확인 필요'였던 맛집·카페를
  TourAPI 이용시간·휴무와 대조해 맞는 곳만 1로 적는다 (decisions.md 안건 2: 맛집 검증완료 3곳 미만 지역은 끔).
  notion_status는 노션 값 그대로 둔다.
- note에 '좌표 출처: TourAPI contentid=N (확인일)'과 '공식 재확인: …' 줄을 남긴다.
  '좌표 출처:' 줄은 notion_import 재가져오기에서도 지켜지고, tourapi_overview가 이 번호로 이야기를 채운다.
- 주소는 .env TOUR_API_SEARCH_URL의 마지막 경로를 detailCommon2·detailIntro2로 바꿔 쓴다. 키는 TOUR_API_KEY.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
from collections.abc import Callable
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
RAW = REPO / "data" / "raw"
OUT = Path(__file__).resolve().parent / "out"
TARGETS = RAW / "tourapi_recheck_v1.csv"
THIRD_PARTY = ("koreacharts.com", "ktriptips.com")
# detailIntro2에서 이용시간·휴무가 들어 있는 칸 (관광지·문화시설·쇼핑·음식점·레포츠)
HOUR_KEYS = ("usetime", "usetimeculture", "opentime", "opentimefood", "usetimeleports")
REST_KEYS = ("restdate", "restdateculture", "restdateshopping", "restdatefood", "restdateleports")
KOREA_LAT = (33.0, 39.0)
KOREA_LNG = (124.0, 132.0)


def official_url(base: str, contentid: str) -> str:
    """키 없는 TourAPI 공통정보 주소. 다시 볼 때는 serviceKey만 붙이면 된다."""
    return f"{base}/detailCommon2?contentId={contentid}&MobileOS=ETC&MobileApp=MysteryTrip&_type=json"


def api_base(search_url: str) -> str:
    """.../KorService2/searchKeyword2?x=y → .../KorService2"""
    return search_url.split("?")[0].rstrip("/").rsplit("/", 1)[0]


def is_third_party(url: str | None) -> bool:
    return not url or any(h in url for h in THIRD_PARTY)


def clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<br\s*/?>", " / ", text or "", flags=re.I)).strip()


def items(payload: dict) -> list[dict]:
    body = (payload.get("response") or {}).get("body") or {}
    got = body.get("items") or {}
    it = got.get("item", []) if isinstance(got, dict) else []
    return it if isinstance(it, list) else [it]


def coords(common: dict) -> tuple[float, float] | None:
    try:
        lat, lng = float(common.get("mapy")), float(common.get("mapx"))
    except (TypeError, ValueError):
        return None
    if KOREA_LAT[0] <= lat <= KOREA_LAT[1] and KOREA_LNG[0] <= lng <= KOREA_LNG[1]:
        return lat, lng
    return None


def intro_text(intro: dict) -> tuple[str, str]:
    hours = " / ".join(clean(intro.get(k)) for k in HOUR_KEYS if clean(intro.get(k)))
    rest = " / ".join(clean(intro.get(k)) for k in REST_KEYS if clean(intro.get(k)))
    return hours, rest


def load_targets(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if (r.get("contentid") or "").strip().isdigit()]
    return [{"name": r["name"].strip(), "region": r["region"].strip(), "contentid": r["contentid"].strip(),
             "promote": (r.get("promote") or "").strip() == "1",
             "hours_match": (r.get("hours_match") or "").strip() == "1",
             "reason": (r.get("reason") or "").strip()} for r in rows]


def make_fetch(key: str, base: str, delay: float = 0.25) -> Callable[[str, dict], dict]:
    import httpx

    def fetch(op: str, params: dict) -> dict:
        q = {"serviceKey": key, "MobileOS": "ETC", "MobileApp": "MysteryTrip", "_type": "json", **params}
        for attempt in range(3):
            try:
                res = httpx.get(f"{base}/{op}", params=q, timeout=15)
                res.raise_for_status()
                time.sleep(delay)
                return res.json()
            except (httpx.HTTPError, ValueError):
                time.sleep(delay * (2 ** attempt) * 4)
        return {}

    return fetch


def collect(targets: list[dict], fetch: Callable[[str, dict], dict], base: str, today: str) -> list[dict]:
    out = []
    for t in targets:
        common = next(iter(items(fetch("detailCommon2", {"contentId": t["contentid"]}))), {})
        ctype = common.get("contenttypeid")
        intro = next(iter(items(fetch("detailIntro2", {"contentId": t["contentid"], "contentTypeId": ctype}))),
                     {}) if ctype else {}
        hours, rest = intro_text(intro)
        out.append({**t, "title": common.get("title") or "", "addr": common.get("addr1") or "",
                    "coords": coords(common), "tour_hours": hours, "tour_rest": rest,
                    "url": official_url(base, t["contentid"]), "checked_at": today})
    return out


def note_lines(r: dict) -> list[str]:
    lines = [f"좌표 출처: TourAPI contentid={r['contentid']} ({r['checked_at']})"]
    recheck = f"공식 재확인: TourAPI detailIntro2 contentid={r['contentid']}"
    if r["tour_hours"] or r["tour_rest"]:
        recheck += f" 이용시간 '{r['tour_hours'] or '-'}' 휴무 '{r['tour_rest'] or '-'}'"
    if r["promote"]:
        recheck += " → 노션 값과 같아 검증완료로 올림"
    if r["reason"]:
        recheck += f" ({r['reason']})"
    return lines + [f"{recheck} ({r['checked_at']})"]


def apply_db(rows: list[dict], dsn: str) -> dict:
    import psycopg

    counts = {"places": 0, "coords": 0, "source": 0, "promoted": 0, "hours_source": 0, "missing": []}
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        for r in rows:
            cur.execute("select id, lat, source_url, coalesce(note, '') from places where name = %s and region = %s",
                        [r["name"], r["region"]])
            got = cur.fetchone()
            if not got:
                counts["missing"].append(f"{r['region']} {r['name']}")
                continue
            pid, lat, src, note = got
            counts["places"] += 1
            if lat is None and r["coords"]:
                cur.execute("update places set lat = %s, lng = %s, coord_source = 'tourapi' where id = %s",
                            [r["coords"][0], r["coords"][1], pid])
                counts["coords"] += 1
            switch = is_third_party(src)
            if switch:
                cur.execute("update places set source_url = %s, checked_at = %s, confidence = '공식' where id = %s",
                            [r["url"], r["checked_at"], pid])
                counts["source"] += 1
            new = [ln for ln in note_lines(r) if ln.split(" (")[0] not in note]
            if new:
                cur.execute("update places set note = nullif(concat_ws('; ', nullif(note, ''), %s::text), '') "
                            "where id = %s", ["; ".join(new), pid])
            if r["hours_match"] and switch:
                for table in ("place_hours", "closure_rules"):
                    cur.execute(f"update {table} set source_url = %s, checked_at = %s "
                                "where place_id = %s and (source_url is null or source_url ~ %s)",
                                [r["url"], r["checked_at"], pid, "|".join(re.escape(h) for h in THIRD_PARTY)])
                    counts["hours_source"] += cur.rowcount
            # promote=1이거나 노션에서 이미 '검증 완료'였던 곳은 좌표가 생기면 올린다 (tourapi_coords와 같은 규칙)
            cur.execute("update places set status = '검증완료' where id = %s and lat is not null "
                        "and status = '확인필요' and (%s or notion_status = '검증완료')", [pid, r["promote"]])
            counts["promoted"] += cur.rowcount
    return counts


def write_preview(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["region", "name", "contentid", "title", "addr", "lat", "lng", "promote", "hours_match",
              "tour_hours", "tour_rest", "reason"]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            lat, lng = r["coords"] or ("", "")
            w.writerow({**r, "lat": lat, "lng": lng, "promote": int(r["promote"]),
                        "hours_match": int(r["hours_match"])})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true", help="DB에 좌표·출처·상태를 쓴다")
    ap.add_argument("--targets", type=Path, default=TARGETS)
    args = ap.parse_args(argv)

    from dotenv import load_dotenv

    load_dotenv(REPO / ".env")
    key, search = os.getenv("TOUR_API_KEY"), os.getenv("TOUR_API_SEARCH_URL")
    if not key or not search:
        print("TOUR_API_KEY·TOUR_API_SEARCH_URL이 .env에 없습니다.", file=sys.stderr)
        return 2
    if not args.targets.exists():
        print(f"대상 목록이 없습니다: {args.targets}", file=sys.stderr)
        return 2
    base = api_base(search)
    rows = collect(load_targets(args.targets), make_fetch(key, base), base, date.today().isoformat())
    write_preview(OUT / "recheck_preview.csv", rows)
    (OUT / "recheck_preview.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    no_xy = [f"{r['region']} {r['name']}" for r in rows if not r["coords"]]
    print(f"대상 {len(rows)}곳, 좌표 못 받음 {len(no_xy)}곳 {no_xy} → {OUT / 'recheck_preview.csv'}")
    if not args.apply:
        return 0
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        print("DATABASE_URL이 없습니다.", file=sys.stderr)
        return 2
    print("DB 반영:", apply_db(rows, dsn))
    return 0


if __name__ == "__main__":
    sys.exit(main())
