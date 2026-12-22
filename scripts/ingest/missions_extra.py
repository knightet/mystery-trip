"""노션 밖에서 보강한 미션 재료 넣기: data/place_missions_extra.csv → place_missions.

    .venv\\Scripts\\python -m scripts.ingest.missions_extra            (미리보기만)
    .venv\\Scripts\\python -m scripts.ingest.missions_extra --apply    (DB에 씀)

- 12/21부터 DB가 원본이다 (안건 11). 노션 재가져오기(notion_import)는 장소의 미션을 지우고 노션 값으로 다시 넣으므로,
  노션 밖에서 고친 미션은 이 파일에 적어 두고 notion_import 끝에 다시 넣는다 (몇 번 돌려도 같음).
- 칸: region,name,mission_type,prompt,accepted_answers,answer_verified,source_url,checked_at,replaces,note
  - accepted_answers: '/'로 나눔 (notion_import와 같음). 퀴즈가 아니면 비움.
  - answer_verified: 1이면 정답을 공식 출처로 확인함. 퀴즈는 1일 때만 쓰인다 (step_content._usable).
  - replaces: 기존 미션 글의 앞부분. 그 글로 시작하는 미션을 이 행으로 바꾼다 (노션 퀴즈를 공식 출처로 올릴 때).
    비우면 (장소, 글)이 같은 행을 고치고 없으면 더한다.
  - note: 근거 문장·이유. DB에는 넣지 않는다.
- 미션 글은 장소 이야기(TourAPI 개요)나 공식 출처에 있는 사실로만 쓴다. 주민이 사는 곳은 조용한 미션만,
  모르는 사람 얼굴이 나오는 사진 미션은 넣지 않는다 (tags-missions 스킬).
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
EXTRA = REPO / "data" / "place_missions_extra.csv"
MISSION_TYPES = ("사진", "찾기", "퀴즈", "구매·체험", "기록", "게임")  # 0001_init.sql place_missions_type_chk
COLS = ["mission_type", "prompt", "accepted_answers", "answer_verified", "source_url", "checked_at"]


def parse_row(r: dict) -> dict:
    """CSV 한 줄 → place_missions 값. 잘못된 줄은 ValueError."""
    mtype = (r.get("mission_type") or "").strip()
    if mtype not in MISSION_TYPES:
        raise ValueError(f"모르는 미션 유형: {mtype!r}")
    prompt = (r.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("미션 글이 비었음")
    answers = [a.strip() for a in (r.get("accepted_answers") or "").split("/") if a.strip()] or None
    verified = (r.get("answer_verified") or "").strip() == "1"
    if mtype == "퀴즈" and verified and not answers:
        raise ValueError("확인한 퀴즈인데 정답이 없음")
    if mtype != "퀴즈" and answers:
        raise ValueError("퀴즈가 아닌데 정답이 있음")
    source = (r.get("source_url") or "").strip() or None
    if verified and not source:
        raise ValueError("정답 확인에 출처가 없음")
    return {
        "region": r["region"].strip(), "name": r["name"].strip(),
        "mission_type": mtype, "prompt": prompt, "accepted_answers": answers, "answer_verified": verified,
        "source_url": source, "checked_at": (r.get("checked_at") or "").strip() or None,
        "replaces": (r.get("replaces") or "").strip() or None,
    }


def load_rows(path: Path = EXTRA) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = []
        for i, r in enumerate(csv.DictReader(f), start=2):
            try:
                rows.append(parse_row(r))
            except (ValueError, KeyError) as e:
                raise SystemExit(f"{path.name} {i}행: {e}") from e
    return rows


def find_existing(existing: list[dict], row: dict) -> dict | None:
    """바꿀 기존 미션: replaces로 시작하는 글, 아니면 같은 글. 이미 바꾼 뒤면 같은 글로 찾는다."""
    for m in existing:
        if m["prompt"] == row["prompt"]:
            return m
    if row["replaces"]:
        for m in existing:
            if m["prompt"].startswith(row["replaces"]):
                return m
    return None


def apply_db(rows: list[dict], dsn: str) -> dict:
    import psycopg
    from psycopg.rows import dict_row

    counts = {"updated": 0, "inserted": 0}
    with psycopg.connect(dsn, prepare_threshold=None, row_factory=dict_row) as conn:
        for row in rows:
            place = conn.execute("select id from places where region = %s and name = %s",
                                 [row["region"], row["name"]]).fetchone()
            if place is None:
                raise SystemExit(f"장소 풀에 없음: {row['region']} {row['name']}")
            existing = conn.execute("select id, prompt from place_missions where place_id = %s order by id",
                                    [place["id"]]).fetchall()
            hit = find_existing(existing, row)
            values = [row[c] for c in COLS]
            if hit:
                conn.execute(f"update place_missions set {', '.join(f'{c} = %s' for c in COLS)}, "
                             "updated_at = now() where id = %s", values + [hit["id"]])
                counts["updated"] += 1
            else:
                conn.execute(f"insert into place_missions (place_id, {', '.join(COLS)}) "
                             f"values (%s, {', '.join('%s' for _ in COLS)})", [place["id"]] + values)
                counts["inserted"] += 1
        conn.commit()
    return counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--apply", action="store_true", help="DB에 쓴다")
    ap.add_argument("--file", type=Path, default=EXTRA)
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    rows = load_rows(args.file)
    for r in rows:
        mark = " (정답 확인)" if r["answer_verified"] else ""
        print(f"  {r['region']} {r['name']} [{r['mission_type']}{mark}] {r['prompt']}")
    print(f"미션 {len(rows)}행 ({args.file.name})")
    if not args.apply:
        return 0
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        from dotenv import load_dotenv

        load_dotenv(REPO / ".env")
        dsn = os.getenv("DATABASE_URL")
    if not dsn:
        print("DATABASE_URL이 없습니다.", file=sys.stderr)
        return 2
    print("DB 반영:", apply_db(rows, dsn))
    return 0


if __name__ == "__main__":
    sys.exit(main())
