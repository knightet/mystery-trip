"""하차 정류장 칸에서 팀 메모 빼기 (12/21 에뮬레이터 실사용 점검 후속).

    .venv\\Scripts\\python -m scripts.ingest.friendly_stops            (바꿀 것만 보여 줌, DB에 안 씀)
    .venv\\Scripts\\python -m scripts.ingest.friendly_stops --apply    (DB에 씀)

- places.nearest_stop은 앱 도착 화면에 "내리는 곳: ..."으로 그대로 나온다.
  "확인 필요", "노선 번호 미확인", "(추정)" 같은 조사 메모가 사용자에게 보이던 22곳을 고친다.
- 새 글은 원래 글에 있던 사실만 남긴다 (주소, 걸어서 몇 분, 택시 권장). 새 사실을 더하지 않는다.
- 원래 글은 버리지 않고 places.note 끝에 "하차 정류장 원문: ..."으로 옮긴다. 사람이 조사를 이어 갈 수 있게.
- DB의 지금 글이 OLD와 똑같을 때만 바꾼다. 누가 먼저 고쳤으면 건너뛴다. 다시 돌려도 바뀔 것이 없으면 아무것도 안 한다.
- 12/21부터 DB가 장소 원본이다 (안건 11). 노션은 고치지 않는다.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "apps" / "api"))

NOTE_PREFIX = "하차 정류장 원문: "

# (지역, 이름): (지금 글, 바꿀 글)
FIXES: dict[tuple[str, str], tuple[str, str]] = {
    ("공주", "곰골식당 (생선구이)"): (
        "공주시 봉황산1길 1-2(반죽동), 풀꽃문학관 옆. 정류장 확인 필요",
        "공주시 봉황산1길 1-2(반죽동), 풀꽃문학관 옆",
    ),
    ("공주", "공주중동성당"): (
        "시내 중심(성당길 6), 공주종합터미널 연계 시내버스 다수 (노선 번호 확인 필요). 제민천·풀꽃문학관에서 도보권",
        "시내 중심(성당길 6), 공주종합터미널에서 시내버스 다수. 제민천·풀꽃문학관에서 도보권",
    ),
    ("공주", "공주한옥마을"): (
        "국립공주박물관·고마나루 인근 (101·125번 공주문예회관 하차 후 도보 가능 여부 확인 필요)",
        "국립공주박물관·고마나루 인근 (101·125번 공주문예회관 정류장)",
    ),
    ("공주", "매향 (막국수·냉면)"): (
        "공주시 백미고을길 18(금성동), 공산성 앞 상가. 정류장 확인 필요",
        "공주시 백미고을길 18(금성동), 공산성 앞 상가",
    ),
    ("공주", "석장리박물관"): (
        "공주시외버스터미널↔석장리박물관 시내버스 1시간 간격, 약 10분 (노선 번호 확인 필요)",
        "공주시외버스터미널에서 시내버스 약 10분 (1시간 간격)",
    ),
    ("공주", "풀꽃문학관"): (
        "시내 중심(봉황로 85-16, 반죽동), 제민천에서 도보권 (버스 노선 확인 필요)",
        "시내 중심(봉황로 85-16, 반죽동), 제민천에서 도보권",
    ),
    ("대전", "대복식당 (얼큰이칼국수)"): (
        "유성구 진잠로140번길 67 (원내동, 서대전IC 근처), 주차장 없음",
        "유성구 진잠로140번길 67 (원내동, 서대전IC 근처)",
    ),
    ("대전", "온천칼국수 (봉명동, 물총칼국수)"): (
        "유성구 온천북로 61 (봉명동, 유성온천역 생활권). 과학관에서 직선 약 3.5km (추정)",
        "유성구 온천북로 61 (봉명동, 유성온천역 생활권)",
    ),
    ("부여", "국립부여박물관"): (
        "동남아파트앞 정류장 하차 후 도보 7분(부여시외버스터미널 근처 우체국·성요셉병원 정류장에서 승차, "
        "환승 없음, 노선 번호 미기재) — 국립부여박물관 '오시는 길'(2014년 작성)",
        "동남아파트앞 정류장 하차 후 도보 7분 (부여시외버스터미널 근처 우체국·성요셉병원 정류장에서 승차, 환승 없음)",
    ),
    ("부여", "궁남지"): (
        "궁남지/동남리 정류장(부여시외버스터미널에서 농어촌버스, 노선 번호 미기재) 또는 "
        "터미널에서 도보 15~20분(약 1.2km) — 부여군 부여10경 안내",
        "궁남지/동남리 정류장(부여시외버스터미널에서 농어촌버스) 또는 터미널에서 도보 15~20분(약 1.2km)",
    ),
    ("부여", "백마강 유람선(구드래나루터)"): (
        "구드래나루터 (부여읍 나루터로 72), 부여 시내에서 도보권 (버스 노선 확인 필요)",
        "구드래나루터 (부여읍 나루터로 72), 부여 시내에서 도보권",
    ),
    ("부여", "백제기와문화관"): (
        "확인 필요 (장암면 의자로 1059, 버스 노선 미확인 → 택시 권장)",
        "장암면 의자로 1059 (택시 권장)",
    ),
    ("부여", "백제문화단지"): (
        "확인 필요 (규암면 백제문로 455, 부여 시내에서 버스 노선 미확인 → 택시 권장)",
        "규암면 백제문로 455 (부여 시내에서 택시 권장)",
    ),
    ("부여", "부여 가림성(성흥산성) 사랑나무"): (
        "확인 필요 (임천면 성흥로97번길 167, 공식 페이지에 대중교통 정보 없음 → 택시 권장)",
        "임천면 성흥로97번길 167 (택시 권장)",
    ),
    ("부여", "부여 왕릉원(능산리 고분군)"): (
        "확인 필요 (부여읍 왕릉로 61, 시내 동쪽 외곽)",
        "부여읍 왕릉로 61, 시내 동쪽 외곽",
    ),
    ("부여", "수북정"): (
        "규암면 규암리, 자온길에서 도보권 (버스 노선 확인 필요)",
        "규암면 규암리, 자온길에서 도보권",
    ),
    ("부여", "신동엽문학관"): (
        "부여읍 신동엽길 12, 부여 시내 (버스 노선 확인 필요, 정림사지·궁남지와 가까움)",
        "부여읍 신동엽길 12, 부여 시내 (정림사지·궁남지와 가까움)",
    ),
    ("세종", "운주산성"): (
        "확인 필요 (TourAPI 상세에 정류장 정보 없음). 전동면 청송리 산 위라 택시 권장",
        "전동면 청송리 산 위 (택시 권장)",
    ),
    ("옥천", "향수호수길"): (
        "확인 필요 — 출발점 옥천선사공원(옥천읍 지용로 340) 인근 정류장 미확인, "
        "도착점 주막마을(안내면 장계리)은 장계관광지 쪽 장계리(30602) 정류장권",
        "출발점은 옥천선사공원(옥천읍 지용로 340), 도착점 주막마을(안내면 장계리)은 장계관광지 쪽 장계리 정류장 근처",
    ),
    ("청주", "청남대"): (
        "공식 '찾아오시는 길'에 시내버스 안내 없음. 청주시티투어버스(청주시관광협의회 043-234-8895) 또는 차량·택시 이용",
        "시내버스 안내 없음. 청주시티투어버스 또는 택시 이용",
    ),
    ("청주", "청주 실내빙상장"): (
        "확인 필요 (청원구 사천로18번길 83, 청주시 페이지에 버스 정보 없음)",
        "청원구 사천로18번길 83",
    ),
    ("청주", "한국공예관 (문화제조창)"): (
        "문화산업단지 앞 정류장 (노선 번호 미확인), 청주 북부터미널에서 도보 약 784m(12분)",
        "문화산업단지 앞 정류장, 청주 북부터미널에서 도보 약 784m(12분)",
    ),
}


def plan_change(region: str, name: str, stop: str | None, note: str | None) -> tuple[str, str] | None:
    """(새 nearest_stop, 새 note). 이 장소를 고칠 게 없거나 DB 글이 OLD와 다르면 None."""
    fix = FIXES.get((region, name))
    if fix is None or stop != fix[0]:
        return None
    old, new = fix
    moved = f"{NOTE_PREFIX}{old}"
    new_note = note if note and moved in note else "; ".join(x for x in (note, moved) if x)
    return new, new_note


def main(argv: list[str] | None = None) -> int:
    from dotenv import load_dotenv

    load_dotenv(REPO / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="DB에 쓴다")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if not os.getenv("DATABASE_URL"):
        print("DATABASE_URL이 없습니다.", file=sys.stderr)
        return 2

    from app.db import connect

    with connect() as conn:
        rows = conn.execute("select id, region, name, nearest_stop, note from places order by region, name").fetchall()
        changes = [(r, c) for r in rows
                   if (c := plan_change(r["region"], r["name"], r["nearest_stop"], r["note"])) is not None]
        for r, (stop, _) in changes:
            print(f"- [{r['region']}] {r['name']}\n    전: {r['nearest_stop']}\n    후: {stop}")
        found = {(r["region"], r["name"]) for r in rows}
        for key in sorted(set(FIXES) - found):
            print(f"! 장소 풀에 없음: {key}")
        print(f"바꿀 장소 {len(changes)}곳 (목록 {len(FIXES)}곳 중)")
        if args.apply and changes:
            for r, (stop, note) in changes:
                conn.execute("update places set nearest_stop = %s, note = %s, updated_at = now() where id = %s",
                             [stop, note, r["id"]])
            conn.commit()
            print(f"DB 반영 {len(changes)}곳")
    return 0


if __name__ == "__main__":
    sys.exit(main())
