"""B9-2 ②' 열린 단계의 탈 버스 번호: 하차 정류장 칸 글에서 번호만 뽑고, 이름·거리·주소는 내보내지 않는다."""

import json
from pathlib import Path

import pytest

from app.services.bus_numbers import VALID, bus_numbers
from tests.test_contracts import openapi, registry  # noqa: F401
from tests.test_trips import client, repo, start, valid  # noqa: F401

FIXTURE = Path(__file__).parent / "fixtures" / "stop_texts.json"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_real_stop_texts(case):
    """실제 DB 검증완료 장소 글 모양 26개 (지저분한 메모 포함)."""
    got = bus_numbers(case["stop"], case["name"])
    assert got == case["expect"]
    assert all(VALID.match(n) for n in got)


@pytest.mark.parametrize("text,expect", [
    ("용두사지철당간 250m (30-1·211·407번 등 15개 노선)", ["30-1", "211", "407"]),  # 요청 예시
    ("(852번 간선, 862·862(단)·863번 순환)", ["852", "862", "863"]),  # (단) 표기는 같은 번호
    ("국무조정실 333m·221/279/801번", ["221", "279", "801"]),
    ("청주시외버스터미널에서 101·105·114번 또는 급행 109번", ["101", "105", "114", "급행109"]),
    ("유성구 진잠로140번길 67 (원내동)", []),  # 주소
    ("도시철도 정부청사역 3번 출구", []),  # 출구
    ("부여읍 성왕로 248번지", []),  # 번지
    ("043-256-8575, 15개 노선, 약 30분, 하루 18회", []),  # 전화·개수·시간
    ("대전역에서 BRT B1 → KDI 하차 → 221번", ["221"]),  # 대전 → 세종 BRT는 빼고 지역 안 버스만
    ("101·125번 공주문예회관 하차 후 도보 가능 여부 확인 필요", []),  # 확인 필요 메모는 믿지 않는다
    ("확인 필요 (버스 노선 미확인 → 택시 권장)", []),
    ("", []),
    (None, []),
])
def test_dirty_texts(text, expect):
    assert bus_numbers(text) == expect


def test_numbers_in_place_name_are_dropped():
    assert bus_numbers("1937번·31번", "도청 그림책정원1937") == ["31"]


def test_open_step_shows_only_numbers(client, registry):  # noqa: F811
    """API: 열린 단계에는 번호만. 정류장 이름·거리·장소 이름은 응답에 없다. 잠긴 단계에는 키가 없다."""
    code = start(client)["share_code"]
    base = f"/api/v1/trips/{code}"
    trip = client.trips.trips.load(code)
    trip.step(2).alight_stop = (
        "대흥동성당 정류장(31·604·612번, 약 90m), 성심당앞 정류장(급행3번). 중앙로역 인근")
    locked = client.get(base).json()["steps"][1]
    assert locked == {"seq": 2, "status": "LOCKED"}

    m1 = client.post(f"{base}/steps/1/arrive").json()["step"]["missions"][0]["mission_id"]
    r = client.post(f"{base}/steps/1/mission", json={"mission_id": m1, "action": "SKIP"})
    nxt = r.json()["next_step"]
    valid(registry, "MissionResponse", r.json())
    assert nxt["status"] == "OPEN" and nxt["bus_numbers"] == ["31", "604", "612", "급행3"]
    step2 = client.get(base).json()["steps"][1]
    assert step2 == nxt
    text = json.dumps(step2, ensure_ascii=False)
    for word in ("대흥동성당", "90m", "성심당", "중앙로", "정류장", "alight_stop", "name"):
        assert word not in text, word

    # 도착하면 지금처럼 하차 정류장 전체 글이 나가고 bus_numbers 키는 없다
    arrived = client.post(f"{base}/steps/2/arrive").json()["step"]
    assert arrived["alight_stop"].startswith("대흥동성당") and "bus_numbers" not in arrived
