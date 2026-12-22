"""FULL 여행 길 안내는 정류장·노선 글자를 ○로 가리지 않는다 (12/22, 계약 PR #96)."""

import pytest

from app.services.trips import serialize_route
from app.transit.kakao_route import RawLeg
from app.transit.route import RouteResult
from tests.test_step_route import TRANSIT, A, B, FakeKakao, _step, service
from tests.test_trips import client, repo, start  # noqa: F401


def test_full_trip_route_is_not_masked():
    """FULL 여행은 장소 이름이 이미 보여서(B9-3) 정류장·노선 글자를 가리지 않는다.
    하차 정류장 키는 여전히 없다."""
    legs = [RawLeg("BUS", 10, 3000, line="성심당순환", board_stop="중앙로역 맞은편", stops=5, path=[A, B])]
    result = RouteResult(True, "KAKAO", total_minutes=10, fare=1500, legs=legs)
    full = serialize_route(_step(), result, "FULL")
    assert (full["legs"][0]["line"], full["legs"][0]["board_stop"]) == ("성심당순환", "중앙로역 맞은편")
    assert "alight_stop" not in full["legs"][0]
    for mode in ("PARTIAL", "RANDOM", None):  # 숨기는 방식이거나 모르면 가린다
        out = serialize_route(_step(), result, mode)
        assert out["legs"][0]["line"] == "○○○순환", mode


@pytest.mark.parametrize("mode,shown", [("FULL", True), ("PARTIAL", False), ("RANDOM", False)])
def test_full_trip_route_api(client, mode, shown):  # noqa: F811
    """API로도: 여행의 공개 방식이 serialize_route까지 간다. 2단계는 성심당 본점."""
    import copy

    body = copy.deepcopy(TRANSIT)
    bus = next(st for st in body["routes"][0]["steps"] if st["properties"]["type"] == "BUS")
    bus["properties"]["stops"][0]["name"] = "성심당 앞"
    client.trips.route, _ = service(FakeKakao(transit=body))
    code = start(client, mode)["share_code"]
    base = f"/api/v1/trips/{code}"
    m1 = client.post(f"{base}/steps/1/arrive").json()["step"]["missions"][0]["mission_id"]
    client.post(f"{base}/steps/1/mission", json={"mission_id": m1, "action": "SKIP"})
    r = client.get(f"{base}/steps/2/route").json()
    board = next(lg["board_stop"] for lg in r["legs"] if lg["mode"] == "BUS")
    assert (board == "성심당 앞") is shown and ("성심당" in board) is shown, board
