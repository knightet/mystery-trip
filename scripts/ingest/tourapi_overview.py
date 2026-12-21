"""장소 이야기 재료(places.story) 채우기: TourAPI 공통정보 조회(detailCommon2)의 overview(개요).

    .venv\\Scripts\\python -m scripts.ingest.tourapi_overview            (미리보기만, out/overview_result.csv)
    .venv\\Scripts\\python -m scripts.ingest.tourapi_overview --apply    (DB에 씀)
    .venv\\Scripts\\python -m scripts.ingest.tourapi_overview --cached-only --apply   (API 안 부르고 저장본만)

- 대상: 좌표를 TourAPI로 잡은 장소 (places.note의 'TourAPI contentid=N'). 그 contentid의 개요만 쓴다. 지어내지 않는다.
- 노션에 이야기 칸이 있으면 그것이 먼저다: story가 비어 있을 때만 쓴다 (--overwrite로 TourAPI 값 갱신).
- 출처는 note에 'TourAPI detailCommon2 contentid=N (확인일)'로 남긴다. places.source_url·checked_at은 노션 값 그대로.
- 받은 개요는 data/raw/tour_overview.json에 모아 둔다 (커밋하지 않음). 다시 돌릴 때 같은 contentid는 부르지 않는다.
- 개요에는 장소 이름·지역 이름이 들어 있다. 키워드 태그로 그대로 쓰면 안 된다 (태그는 A6가 만든다).
- 주소는 .env TOUR_API_SEARCH_URL의 마지막 경로(searchKeyword2)를 detailCommon2로 바꿔 쓴다. 키는 TOUR_API_KEY.
"""

from __future__ import annotations

import argparse
import csv
import html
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
CACHE = RAW / "tour_overview.json"
CONTENTID = re.compile(r"TourAPI contentid=(\d+)")
SOURCE_TAG = "이야기 출처: TourAPI detailCommon2"


def contentid_from_note(note: str | None) -> str | None:
    m = CONTENTID.search(note or "")
    return m.group(1) if m else None


def clean_overview(raw: str | None) -> str | None:
    """HTML 태그·엔티티를 빼고 줄바꿈을 정리한다. 비면 None."""
    if not raw:
        return None
    text = re.sub(r"(?i)<br\s*/?>", "\n", raw)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = "\n".join(re.sub(r"[ \t\u00a0]+", " ", line).strip() for line in text.splitlines())
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text or None


def overview_item(body: dict) -> dict | None:
    try:
        items = body["response"]["body"]["items"]
    except (KeyError, TypeError):
        return None
    item = items.get("item") if isinstance(items, dict) else None
    if isinstance(item, list):
        item = item[0] if item else None
    return item if isinstance(item, dict) else None


def make_fetch(search_url: str, key: str, delay: float = 0.3) -> Callable[[str], dict]:
    import httpx

    url = search_url.rsplit("/", 1)[0] + "/detailCommon2"

    def fetch(contentid: str) -> dict:
        params = {"serviceKey": key, "MobileOS": "ETC", "MobileApp": "SecretTrip", "_type": "json",
                  "contentId": contentid}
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


def load_cache(path: Path = CACHE) -> dict[str, dict]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def collect(targets: list[dict], fetch: Callable[[str], dict] | None, cache: dict[str, dict],
            today: str) -> tuple[list[dict], list[dict]]:
    """targets [{name, region, contentid}] → (쓸 것, 못 쓴 것). cache는 제자리에서 채운다."""
    done, missing = [], []
    for t in targets:
        cid = t["contentid"]
        if cid not in cache and fetch is not None:
            item = overview_item(fetch(cid))
            if item is not None:
                cache[cid] = {"title": item.get("title"), "overview": clean_overview(item.get("overview")),
                              "modifiedtime": item.get("modifiedtime"), "fetched": today}
        got = cache.get(cid)
        if got and got.get("overview"):
            done.append({**t, "story": got["overview"], "title": got.get("title"), "fetched": got["fetched"]})
        else:
            missing.append({**t, "reason": "개요 없음" if got else "응답 없음"})
    return done, missing


def load_targets(dsn: str) -> list[dict]:
    import psycopg

    with psycopg.connect(dsn, prepare_threshold=None) as conn:
        rows = conn.execute("select name, region, note from places where coord_source = 'tourapi'").fetchall()
    out = []
    for name, region, note in rows:
        cid = contentid_from_note(note)
        if cid:
            out.append({"name": name, "region": region, "contentid": cid})
    return out


def apply_db(done: list[dict], dsn: str, overwrite: bool = False) -> int:
    import psycopg

    n = 0
    with psycopg.connect(dsn, prepare_threshold=None) as conn, conn.cursor() as cur:
        for d in done:
            tag = f"{SOURCE_TAG} contentid={d['contentid']} ({d['fetched']})"
            cur.execute(
                f"""update places set story = %s,
                       note = case when coalesce(note, '') like %s then note
                                   else concat_ws('; ', nullif(note, ''), %s::text) end
                   where name = %s and region = %s {"" if overwrite else "and story is null"}""",
                [d["story"], f"%{SOURCE_TAG}%", tag, d["name"], d["region"]],
            )
            n += cur.rowcount
        conn.commit()
    return n


def report_empty(dsn: str) -> list[tuple[str, str, bool, bool]]:
    """검증완료 중 tag_material·story가 빈 곳."""
    import psycopg

    with psycopg.connect(dsn, prepare_threshold=None) as conn:
        return conn.execute(
            "select region, name, tag_material is null or tag_material = '', story is null or story = '' "
            "from places where status = '검증완료' "
            "and (tag_material is null or tag_material = '' or story is null or story = '') order by region, name"
        ).fetchall()


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv(REPO / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="DB places.story에 쓴다")
    ap.add_argument("--cached-only", action="store_true", help="API를 부르지 않고 data/raw/tour_overview.json만")
    ap.add_argument("--overwrite", action="store_true", help="story가 있어도 TourAPI 개요로 바꾼다")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        print("DATABASE_URL이 없습니다.", file=sys.stderr)
        return 2
    fetch = None
    if not args.cached_only:
        url, key = os.getenv("TOUR_API_SEARCH_URL"), os.getenv("TOUR_API_KEY")
        if url and key:
            fetch = make_fetch(url, key)
        else:
            print("TOUR_API_SEARCH_URL / TOUR_API_KEY가 없어 저장본만 씁니다.", file=sys.stderr)
    cache = load_cache()
    targets = load_targets(dsn)
    done, missing = collect(targets, fetch, cache, date.today().isoformat())
    if cache:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "overview_result.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["name", "region", "contentid", "title", "chars", "reason"],
                           extrasaction="ignore")
        w.writeheader()
        w.writerows([{**d, "chars": len(d["story"])} for d in done] + missing)
    print(f"대상 {len(targets)} / 개요 있음 {len(done)} / 없음 {len(missing)} → {OUT / 'overview_result.csv'}")
    if args.apply:
        print("DB 반영(story):", apply_db(done, dsn, args.overwrite))
        empty = report_empty(dsn)
        print(f"검증완료 중 재료가 빈 곳 {len(empty)}곳 (tag_material 빔 / story 빔):")
        for region, name, no_tag, no_story in empty:
            print(f"  {region} {name}: {'태그재료 빔 ' if no_tag else ''}{'이야기 빔' if no_story else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
