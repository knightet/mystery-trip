"""kakao_place_id·kakao_place_url 채우기 (B4). 카카오 로컬 '키워드로 장소 검색'.

    .venv\\Scripts\\python -m scripts.ingest.kakao_ids            (미리보기: out/kakao_ids.csv)
    .venv\\Scripts\\python -m scripts.ingest.kakao_ids --apply    (DB에 id·url만 씀)

- 저장하는 것은 id와 place_url 두 개뿐이다. 카카오의 좌표·이름·주소는 매칭에만 쓰고 버린다
  (파일에도 남기지 않는다). 좌표를 TourAPI·직접 입력 좌표 근처로 좁힐 때만 x·y를 요청에 넣는다.
- 이름이 하나로 정해지지 않으면 넣지 않고 out/kakao_review.csv (후보 id·url만).
- 사람이 고른 id는 data/raw/kakao_pick.csv(name,region,kakao_place_id)에 적는다. 이 파일이 검색보다 먼저다
  (검색을 부르지 않음). 링크는 id로 만든다. data/raw라 커밋하지 않는다.
- 키: KAKAO_REST_API_KEY (서버 .env). 앱용 네이티브 키와 다르다.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path

from scripts.ingest.tourapi_coords import REGION_ADDR, name_keys, norm

REPO = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "out"
PICKS = REPO / "data" / "raw" / "kakao_pick.csv"
SEARCH_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"


def match_kakao(place_name: str, region: str, docs: list[dict]) -> tuple[dict | None, list[dict]]:
    words = REGION_ADDR[region]
    in_region = [d for d in docs if any(w in (d.get("address_name") or d.get("road_address_name") or "")
                                        for w in words)]
    keys = name_keys(place_name)
    exact = [d for d in in_region if norm(d.get("place_name", "")) in keys]
    if len(exact) == 1:
        return exact[0], in_region
    if not exact:
        # 비슷한 이름은 카카오 이름이 우리 이름으로 '시작'할 때만 (지역 이름 머리는 뗀다).
        # 이름이 가운데 들어 있기만 한 곳(예: '컵넛 청주상당산성점' 카페)은 고르지 않는다 (12/21 점검)
        loose = [d for d in in_region if any(_strip_region(norm(d.get("place_name", "")), region).startswith(k)
                                             for k in keys)]
        if len(loose) == 1:
            return loose[0], in_region
    return None, in_region


def _strip_region(name: str, region: str) -> str:
    return name[len(region):] if name.startswith(region) and len(name) > len(region) else name


def keep_only_allowed(doc: dict) -> dict:
    """저장해도 되는 두 칸만 남긴다 (AGENTS.md 데이터 규칙)."""
    return {"kakao_place_id": str(doc["id"]), "kakao_place_url": doc.get("place_url")}


def make_fetch(key: str, delay: float = 0.2) -> Callable[[str, float | None, float | None], list[dict]]:
    import httpx

    def fetch(query: str, lat: float | None, lng: float | None) -> list[dict]:
        params: dict = {"query": query, "size": 15}
        if lat is not None and lng is not None:
            params.update({"x": lng, "y": lat, "radius": 2000, "sort": "distance"})
        for attempt in range(3):
            try:
                res = httpx.get(SEARCH_URL, params=params, headers={"Authorization": f"KakaoAK {key}"}, timeout=10)
                res.raise_for_status()
                time.sleep(delay)
                return res.json().get("documents", [])
            except (httpx.HTTPError, ValueError):
                time.sleep(delay * (2 ** attempt) * 5)
        return []

    return fetch


def place_url(kakao_id: str) -> str:
    return f"http://place.map.kakao.com/{kakao_id}"  # 카카오 응답의 place_url과 같은 모양


def load_picks(path: Path = PICKS) -> dict[tuple[str, str], str]:
    """사람이 고른 카카오 id. 숫자가 아닌 id나 빈 칸 줄은 버린다. 이름에 쉼표가 있으면 따옴표로 감싼다."""
    if not path.exists():
        return {}
    out = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            kid = (r.get("kakao_place_id") or "").strip()
            if r.get("name") and r.get("region") and kid.isdigit():
                out[(r["name"].strip(), r["region"].strip())] = kid
    return out


def resolve(places: list[dict], fetch, picks: dict | None = None) -> tuple[list[dict], list[dict]]:
    done, review = [], []
    picks = picks or {}
    for p in places:
        if kid := picks.get((p["name"], p["region"])):
            done.append({"name": p["name"], "region": p["region"], "kakao_place_id": kid,
                         "kakao_place_url": place_url(kid)})
            continue
        query = f"{p['region']} {p['name'].split('(')[0].strip()}"
        doc, cands = match_kakao(p["name"], p["region"], fetch(query, p.get("lat"), p.get("lng")))
        if doc:
            done.append({"name": p["name"], "region": p["region"], **keep_only_allowed(doc)})
        else:
            review.append({"name": p["name"], "region": p["region"],
                           "reason": "후보 여러 개" if len(cands) > 1 else "맞는 결과 없음",
                           "candidates": " | ".join(f"{c['id']} {c.get('place_url')}" for c in cands[:5])})
    return done, review


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv(REPO / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--picks", type=Path, default=PICKS, help="사람이 고른 id (name,region,kakao_place_id)")
    args = ap.parse_args(argv)
    key, dsn = os.getenv("KAKAO_REST_API_KEY"), os.getenv("DATABASE_URL")
    if not key or not dsn:
        print("KAKAO_REST_API_KEY와 DATABASE_URL이 필요합니다.", file=sys.stderr)
        return 2
    import psycopg

    with psycopg.connect(dsn, prepare_threshold=None) as conn:
        rows = conn.execute("select name, region, lat, lng from places "
                            "where kakao_place_id is null and status <> '제외'").fetchall()
    places = [{"name": n, "region": r, "lat": float(a) if a is not None else None,
               "lng": float(b) if b is not None else None} for n, r, a, b in rows]
    done, review = resolve(places, make_fetch(key), load_picks(args.picks))
    OUT.mkdir(exist_ok=True)
    for path, data, fields in ((OUT / "kakao_ids.csv", done, ["name", "region", "kakao_place_id", "kakao_place_url"]),
                               (OUT / "kakao_review.csv", review, ["name", "region", "reason", "candidates"])):
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(data)
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"대상 {len(places)} / id 정함 {len(done)} / 사람이 볼 것 {len(review)} → {OUT}")
    if args.apply:
        with psycopg.connect(dsn, prepare_threshold=None) as conn, conn.cursor() as cur:
            for d in done:
                cur.execute("update places set kakao_place_id = %s, kakao_place_url = %s "
                            "where name = %s and region = %s",
                            [d["kakao_place_id"], d["kakao_place_url"], d["name"], d["region"]])
            conn.commit()
        print(f"DB 반영: {len(done)}곳")
    return 0


if __name__ == "__main__":
    sys.exit(main())
