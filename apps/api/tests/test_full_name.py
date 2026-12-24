"""B9-3: FULL 여행은 여행 중에도 장소 이름이 보인다. 하차 정류장·미션은 FULL이어도 도착 전에는 없다."""

import json

import pytest

from app.repo.trips import StepRecord
from app.services.trips import serialize_public_step
from tests.test_contracts import openapi, registry  # noqa: F401
from tests.test_trips import client, repo, start, valid  # noqa: F401

BEFORE = ("LOCKED", "OPEN")
HIDDEN_BEFORE_ARRIVAL = {"alight_stop", "missions", "mission_result", "arrived_at", "kakao_place_url",
                         "photo_url"}


def names(steps):
    return [s.get("name") for s in steps]


def test_full_trip_shows_names_on_locked_and_open_steps(client, registry):  # noqa: F811
    data = start(client, "FULL")
    valid(registry, "TripCreateResponse", data)
    steps = data["trip"]["steps"]
    assert [s["status"] for s in steps] == ["OPEN", "LOCKED", "LOCKED"]
    assert names(steps) == ["이응노미술관", "성심당 본점", "상소동 산림욕장"]
    # PARTIAL 여행과 비교해 name 하나만 더 있다 (다른 칸은 방식과 상관없음)
    hidden = start(client, "PARTIAL")["trip"]["steps"]
    for s, h in zip(steps, hidden, strict=True):
        assert {k: v for k, v in s.items() if k != "name"} == {k: v for k, v in h.items()}
    for s in steps:
        assert not (HIDDEN_BEFORE_ARRIVAL & s.keys()), s
    text = json.dumps(data, ensure_ascii=False)
    assert "시립미술관 정류장" not in text and "accepted_answers" not in text and "고암" not in text
    assert client.get(f"/api/v1/trips/{data['share_code']}").json() == data["trip"]


@pytest.mark.parametrize("mode", ["PARTIAL", "RANDOM"])
def test_partial_random_have_no_name_key(client, registry, mode):  # noqa: F811
    data = start(client, mode)
    valid(registry, "TripCreateResponse", data)
    assert all("name" not in s for s in data["trip"]["steps"])
    text = json.dumps(data, ensure_ascii=False)
    assert not any(n in text for n in ("이응노", "성심당", "상소동"))


@pytest.mark.parametrize("mode", ["FULL", "PARTIAL", "RANDOM"])
def test_next_step_and_arrive_follow_the_mode(client, registry, mode):  # noqa: F811
    """미션 뒤 열리는 다음 단계(next_step)도 같은 규칙. 도착하면 모든 방식에서 전체가 나간다."""
    base = f"/api/v1/trips/{start(client, mode)['share_code']}"
    m1 = client.post(f"{base}/steps/1/arrive").json()["step"]["missions"][0]["mission_id"]
    r = client.post(f"{base}/steps/1/mission", json={"mission_id": m1, "action": "SKIP"}).json()
    valid(registry, "MissionResponse", r)
    nxt = r["next_step"]
    assert nxt["status"] == "OPEN" and not (HIDDEN_BEFORE_ARRIVAL & nxt.keys())
    assert ("name" in nxt) == (mode == "FULL")
    if mode == "FULL":
        assert nxt["name"] == "성심당 본점"
    trip = client.get(base).json()
    valid(registry, "TripPublic", trip)
    assert [("name" in s) for s in trip["steps"]] == [True, mode == "FULL", mode == "FULL"]

    arrived = client.post(f"{base}/steps/2/arrive").json()["step"]
    assert arrived["name"] == "성심당 본점" and "alight_stop" in arrived and arrived["missions"]


def test_serialize_only_adds_name_before_arrival():
    """숨김 한 곳(serialize_public_step): FULL이 바꾸는 건 도착 전 단계의 name 하나뿐이다."""
    def step(status):
        return StepRecord(seq=2, place_id="p", status=status, planned_arrive_at=None, planned_leave_at=None,
                          tags=["빵집"], missions=[], name="성심당 본점", category="맛집·카페", lat=36.3,
                          lng=127.4, alight_stop="대흥동성당 정류장", kakao_place_url=None)

    for status in BEFORE:
        full = serialize_public_step(step(status), "FULL")
        hidden = serialize_public_step(step(status), "PARTIAL")
        rest = {k: v for k, v in hidden.items() if k not in ("seq", "status")}
        assert full == {"seq": 2, "status": status, "name": "성심당 본점", **rest}
        assert "name" not in hidden and "alight_stop" not in full
    for status in ("ARRIVED", "DONE", "SKIPPED"):
        assert serialize_public_step(step(status), "FULL") == serialize_public_step(step(status), "RANDOM")
