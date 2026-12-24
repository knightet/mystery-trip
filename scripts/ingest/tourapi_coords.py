"""장소 좌표 채우기 (B4): TourAPI 키워드 검색의 mapx(경도)·mapy(위도), 안 되면 data/raw/coords_manual.csv.

    .venv\\Scripts\\python -m scripts.ingest.tourapi_coords --manual-only           (키 승인 전)
    .venv\\Scripts\\python -m scripts.ingest.tourapi_coords                         (미리보기만)
    .venv\\Scripts\\python -m scripts.ingest.tourapi_coords --apply                 (DB에 씀)

- 좌표는 TourAPI 또는 팀이 직접 넣은 값만 쓴다. 카카오·네이버·구글 지도 값은 쓰지 않는다.
- 이름이 딱 하나 맞을 때만 넣는다. 여러 개·0개면 out/coords_review.csv로 남기고 사람이 고른다.
- 사람이 고른 TourAPI 결과는 data/raw/coords_tourapi_pick.csv(name,region,contentid,title,lat,lng)에 적는다.
  lat·lng는 그 contentid 응답의 mapy·mapx 그대로. 이 파일이 자동 검색보다 먼저다.
- 좌표가 들어가고 노션 상태가 '검증 완료'인 장소만 status='검증완료'로 올린다.
- 엔드포인트 주소는 공공데이터포털 승인 화면의 주소를 .env TOUR_API_SEARCH_URL에 넣는다
  (KorService1/2 버전 차이 때문에 코드에 박지 않는다). 키는 TOUR_API_KEY.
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

# TourAPI 주소(addr1)에서 지역을 알아보는 말. 키는 config/regions.json의 name_ko와 같아야 한다.
REGION_ADDR = {
    "대전": ["대전광역시", "대전 "],
    "공주": ["공주시"],
    "세종": ["세종특별자치시", "세종시"],
    "부여": ["부여군"],
    "청주": ["청주시"],
    # v1 지역 (regions.json [contract] 머지 전에도 0002 마이그레이션 뒤 데이터는 넣을 수 있다)
    "논산": ["논산시"],
    "금산": ["금산군"],
    "옥천": ["옥천군"],
    # 인구감소지역 (0003·0005·0008)
    "영동": ["영동군"],
    "무주": ["무주군"],
    "김제": ["김제시"],
    "보령": ["보령시"],
    "예산": ["예산군"],
    "정읍": ["정읍시"],
    "남원": ["남원시"],
    "밀양": ["밀양시"],
    "제천": ["제천시"],
    "안동": ["안동시"],
    "통영": ["통영시"],
    "단양": ["단양군"],
    "영주": ["영주시"],
    "청도": ["청도군"],
    "서천": ["서천군"],
    "장성": ["장성군"],
    "곡성": ["곡성군"],
    "구례": ["구례군"],
    "임실": ["임실군"],
    "함안": ["함안군"],
}
KOREA_LAT = (33.0, 39.0)
KOREA_LNG = (124.0, 132.0)


def norm(name: str) -> str:
    """괄호·공백·가운뎃점을 빼고 비교한다. '갑사·오리숲' → '갑사오리숲'."""
    name = re.sub(r"\([^)]*\)", "", name)
    return re.sub(r"[\s·・,]", "", name).lower()


def name_keys(name: str) -> set[str]:
    """'공주한옥마을' / '새이학가든 (공주국밥)' / '갑사·오리숲' → 비교에 쓸 이름 후보들."""
    keys = {norm(name)}
    keys |= {norm(x) for x in re.split(r"[·,]", re.sub(r"\([^)]*\)", "", name)) if norm(x)}
    return {k for k in keys if len(k) >= 2}


def in_korea(lat: float, lng: float) -> bool:
    return KOREA_LAT[0] <= lat <= KOREA_LAT[1] and KOREA_LNG[0] <= lng <= KOREA_LNG[1]


# ---------------------------------------------------------------- TourAPI
def tour_items(payload: dict) -> list[dict]:
    """응답 JSON → item 목록. 결과가 0건이면 items가 ''로 온다."""
    body = payload.get("response", {}).get("body", {})
    items = body.get("items") or {}
    item = items.get("item", []) if isinstance(items, dict) else []
    return item if isinstance(item, list) else [item]


def match_tour(place_name: str, region: str, items: list[dict]) -> tuple[dict | None, list[dict]]:
    """(하나로 정해진 결과, 후보 목록). 정해지지 않으면 첫 값은 None."""
    addr_words = REGION_ADDR[region]
    in_region = [it for it in items if any(w in (it.get("addr1") or "") for w in addr_words)]
    keys = name_keys(place_name)
    exact = [it for it in in_region if norm(it.get("title", "")) in keys]
    if len(exact) == 1:
        return exact[0], in_region
    if not exact:
        loose = [it for it in in_region if any(k in norm(it.get("title", "")) for k in keys)]
        if len(loose) == 1:
            return loose[0], in_region
    return None, in_region


def tour_coords(item: dict) -> tuple[float, float] | None:
    try:
        lng, lat = float(item["mapx"]), float(item["mapy"])  # mapx = 경도, mapy = 위도
    except (KeyError, TypeError, ValueError):
        return None
    return (lat, lng) if in_korea(lat, lng) else None


def make_tour_fetch(url: str, key: str, delay: float = 0.3) -> Callable[[str], dict]:
    import httpx

    def fetch(keyword: str) -> dict:
        params = {"serviceKey": key, "MobileOS": "ETC", "MobileApp": "MysteryTrip", "_type": "json",
                  "keyword": keyword, "numOfRows": 20, "pageNo": 1}
        for attempt in range(3):
            try:
                res = httpx.get(url, params=params, timeout=10)
                res.raise_for_status()
                time.sleep(delay)
                return res.json()
            except (httpx.HTTPError, ValueError):
                time.sleep(delay * (2 ** attempt) * 3)
        return {}

    return fetch


# ---------------------------------------------------------------- 직접 입력
def load_manual(path: Path) -> dict[tuple[str, str], dict]:
    """coords_manual.csv: name,region,lat,lng,source_url (data/raw/README.md)."""
    if not path.exists():
        return {}
    out = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            try:
                lat, lng = float(row["lat"]), float(row["lng"])
            except (KeyError, ValueError):
                continue
            if not in_korea(lat, lng) or not (row.get("source_url") or "").strip():
                continue  # 출처 없는 좌표·뒤바뀐 좌표는 쓰지 않는다
            out[(row["name"].strip(), row["region"].strip())] = {
                "lat": lat, "lng": lng, "source_url": row["source_url"].strip()}
    return out


def load_picks(path: Path) -> dict[tuple[str, str], dict]:
    """coords_tourapi_pick.csv: 사람이 coords_review.csv 후보에서 고른 TourAPI 결과."""
    if not path.exists():
        return {}
    out = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            try:
                lat, lng = float(row["lat"]), float(row["lng"])
            except (KeyError, ValueError):
                continue
            if not in_korea(lat, lng) or not (row.get("contentid") or "").strip():
                continue
            out[(row["name"].strip(), row["region"].strip())] = {
                "lat": lat, "lng": lng, "contentid": row["contentid"].strip(), "title": row.get("title", "")}
    return out


# ---------------------------------------------------------------- 실행
def resolve(places: list[dict], fetch: Callable[[str], dict] | None, manual: dict,
            picks: dict | None = None) -> tuple[list[dict], list[dict]]:
    """places: [{id?, name, region}] → (좌표 정해진 행, 사람이 볼 행). 순서: 고른 값 → 자동 검색 → 직접 입력."""
    done, review = [], []
    today = date.today().isoformat()
    picks = picks or {}
    for p in places:
        name, region = p["name"], p["region"]
        got = None
        cands: list[dict] = []
        if pk := picks.get((name, region)):
            got = {"lat": pk["lat"], "lng": pk["lng"], "coord_source": "tourapi",
                   "source_url": f"TourAPI contentid={pk['contentid']}", "title": pk["title"]}
        elif fetch:
            keyword = re.sub(r"\([^)]*\)", "", name).split("·")[0].strip()
            item, cands = match_tour(name, region, tour_items(fetch(keyword)))
            if item and (c := tour_coords(item)):
                got = {"lat": c[0], "lng": c[1], "coord_source": "tourapi",
                       "source_url": f"TourAPI contentid={item.get('contentid')}", "title": item.get("title")}
        if not got and (m := manual.get((name, region))):
            got = {"lat": m["lat"], "lng": m["lng"], "coord_source": "manual", "source_url": m["source_url"],
                   "title": name}
        if got:
            done.append({"id": p.get("id"), "name": name, "region": region, **got, "checked_at": today})
        else:
            review.append({
                "name": name, "region": region,
                "reason": "TourAPI 결과 여러 개" if len(cands) > 1 else "맞는 결과 없음",
                "candidates": " | ".join(f"{c.get('title')} ({c.get('addr1')}) id={c.get('contentid')}"
                                         for c in cands[:5]),
            })
    return done, review


def apply_db(done: list[dict], dsn: str) -> dict:
    import psycopg

    n = 0
    with psycopg.connect(dsn, prepare_threshold=None) as conn, conn.cursor() as cur:
        for d in done:
            cur.execute(
                """update places set lat = %s, lng = %s, coord_source = %s,
                       note = concat_ws('; ', nullif(note, ''), %s::text)
                   where name = %s and region = %s and lat is null""",
                [d["lat"], d["lng"], d["coord_source"], f"좌표 출처: {d['source_url']} ({d['checked_at']})",
                 d["name"], d["region"]],
            )
            n += cur.rowcount
        cur.execute("""update places set status = '검증완료'
                       where notion_status = '검증완료' and status = '확인필요' and lat is not null""")
        promoted = cur.rowcount
        conn.commit()
    return {"coords_written": n, "promoted": promoted}


def same_point(a: tuple[float, float], b: tuple[float, float], tol: float = 2e-6) -> bool:
    """DB는 numeric(9,6)이라 소수 6자리에서 반올림된다."""
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def relink(places: list[dict], fetch: Callable[[str], dict] | None, picks: dict) -> tuple[list[dict], list[dict]]:
    """좌표는 있는데 출처(contentid) 메모가 지워진 장소: 다시 찾아 **DB 좌표와 같은 결과일 때만** 출처를 잇는다.
    좌표는 바꾸지 않는다. places: [{name, region, lat, lng}]."""
    linked, missed = [], []
    for p in places:
        done, _ = resolve([p], fetch, {}, picks)
        got = done[0] if done and done[0]["coord_source"] == "tourapi" else None
        if got and same_point((float(got["lat"]), float(got["lng"])), (p["lat"], p["lng"])):
            linked.append({"name": p["name"], "region": p["region"], "source_url": got["source_url"],
                           "title": got["title"], "checked_at": got["checked_at"]})
        else:
            missed.append({"name": p["name"], "region": p["region"],
                           "reason": "좌표가 다른 결과" if got else "맞는 결과 없음"})
    return linked, missed


def apply_relink(linked: list[dict], dsn: str) -> int:
    import psycopg

    n = 0
    with psycopg.connect(dsn, prepare_threshold=None) as conn, conn.cursor() as cur:
        for d in linked:
            cur.execute(
                """update places set note = concat_ws('; ', nullif(note, ''), %s::text)
                   where name = %s and region = %s and coord_source = 'tourapi'
                     and coalesce(note, '') !~ 'TourAPI contentid='""",
                [f"좌표 출처: {d['source_url']} ({d['checked_at']})", d["name"], d["region"]],
            )
            n += cur.rowcount
        conn.commit()
    return n


def load_targets(args, dsn: str | None) -> list[dict]:
    if args.from_preview or not dsn:
        data = json.loads((OUT / "import_preview.json").read_text(encoding="utf-8"))
        return [{"name": r["place"]["name"], "region": r["place"]["region"]}
                for r in data["places"] if r["place"]["lat"] is None and r["place"]["status"] != "제외"]
    import psycopg

    with psycopg.connect(dsn, prepare_threshold=None) as conn:
        rows = conn.execute("select name, region from places where lat is null and status <> '제외'").fetchall()
    return [{"name": n, "region": r} for n, r in rows]


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv(REPO / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("--manual-only", action="store_true", help="TourAPI를 부르지 않고 coords_manual.csv만")
    ap.add_argument("--apply", action="store_true", help="DB에 좌표를 쓰고 검증완료로 올림")
    ap.add_argument("--from-preview", action="store_true", help="DB 대신 out/import_preview.json에서 대상 읽기")
    ap.add_argument("--manual", type=Path, default=RAW / "coords_manual.csv")
    ap.add_argument("--picks", type=Path, default=RAW / "coords_tourapi_pick.csv")
    ap.add_argument("--relink", action="store_true",
                    help="좌표는 있는데 출처 메모가 없는 TourAPI 장소의 contentid를 다시 잇기 (좌표가 같을 때만)")
    args = ap.parse_args(argv)

    dsn = os.getenv("DATABASE_URL")
    fetch = None
    if not args.manual_only:
        url, key = os.getenv("TOUR_API_SEARCH_URL"), os.getenv("TOUR_API_KEY")
        if not url or not key:
            print("TOUR_API_SEARCH_URL / TOUR_API_KEY가 없어 coords_manual.csv만 씁니다.", file=sys.stderr)
        else:
            fetch = make_tour_fetch(url, key)
    if args.relink:
        return main_relink(args, dsn, fetch)
    targets = load_targets(args, dsn)
    done, review = resolve(targets, fetch, load_manual(args.manual), load_picks(args.picks))
    write_csv(OUT / "coords_result.csv", done,
              ["name", "region", "lat", "lng", "coord_source", "source_url", "title", "checked_at"])
    write_csv(OUT / "coords_review.csv", review, ["name", "region", "reason", "candidates"])
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"대상 {len(targets)} / 좌표 정함 {len(done)} / 사람이 볼 것 {len(review)} → {OUT}")
    if args.apply:
        if not dsn:
            print("DATABASE_URL이 없습니다.", file=sys.stderr)
            return 2
        print("DB 반영:", apply_db(done, dsn))
    return 0


def main_relink(args, dsn: str | None, fetch) -> int:
    if not dsn:
        print("DATABASE_URL이 없습니다.", file=sys.stderr)
        return 2
    import psycopg

    with psycopg.connect(dsn, prepare_threshold=None) as conn:
        rows = conn.execute("select name, region, lat, lng from places where coord_source = 'tourapi' "
                            "and coalesce(note, '') !~ 'TourAPI contentid='").fetchall()
    places = [{"name": n, "region": r, "lat": float(a), "lng": float(b)} for n, r, a, b in rows]
    linked, missed = relink(places, fetch, load_picks(args.picks))
    write_csv(OUT / "relink_result.csv", linked, ["name", "region", "source_url", "title", "checked_at"])
    write_csv(OUT / "relink_missed.csv", missed, ["name", "region", "reason"])
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"출처 없는 TourAPI 장소 {len(places)} / 다시 이음 {len(linked)} / 못 이음 {len(missed)} → {OUT}")
    for m in missed:
        print(f"  못 이음: {m['region']} {m['name']} ({m['reason']})")
    if args.apply:
        print("DB 반영:", apply_relink(linked, dsn))
    return 0


if __name__ == "__main__":
    sys.exit(main())
