"""현재 위치 → 열린 단계 길 안내 (POST .../steps/{seq}/route, 12/22). 네트워크·DB 없음."""

import json
import logging

import pytest

from tests.test_contracts import openapi, registry  # noqa: F401
from tests.test_step_route import B, at_step2, service
from tests.test_trips import client, repo, start, valid  # noqa: F401

HERE = (36.3504, 127.3845)  # 대전시청 근처


def ask(client, base, seq=2, here=HERE):  # noqa: F811
    return client.post(f"{base}/steps/{seq}/route", json={"lat": here[0], "lng": here[1]})


def test_starts_where_the_phone_is_and_forgets_it(client, registry, caplog):  # noqa: F811
    client.trips.route, fake = service()
    code, base = at_step2(client)
    with caplog.at_level(logging.INFO):
        r = ask(client, base)
    assert r.status_code == 200, r.text
    route = r.json()
    valid(registry, "StepRoute", route)
    assert route["available"] and route["seq"] == 2
    params = fake.calls[0][1]
    assert (float(params["start_y"]), float(params["start_x"])) == HERE
    assert (float(params["end_y"]), float(params["end_x"])) == B
    assert route["legs"][0]["path"][0] == list(HERE) and route["legs"][-1]["path"][-1] == list(B)
    text = json.dumps(route, ensure_ascii=False)
    for word in ("성심당", "중앙로", "alight", "landing"):  # GET과 같은 숨김 규칙
        assert word not in text, word
    kept = json.dumps(client.trips.trips.load(code).__dict__, default=str, ensure_ascii=False)
    for secret in (str(HERE[0]), str(HERE[1])):  # 위치는 로그에도 여행 기록에도 없다
        assert secret not in caplog.text and secret not in kept


def test_asking_again_uses_the_new_position(client):  # noqa: F811
    client.trips.route, fake = service()
    _, base = at_step2(client)
    ask(client, base)
    ask(client, base, here=(36.34, 127.40))
    starts = [float(p["start_y"]) for n, p, _ in fake.calls if n == "publictraffic"]
    assert starts == [HERE[0], 36.34]


def test_first_step_works_without_a_known_origin(client):  # noqa: F811
    """GET이면 NO_ORIGIN인 단계(대전 시내 1번)도 현재 위치가 있으면 길을 찾는다."""
    client.trips.route, _ = service()
    base = f"/api/v1/trips/{start(client)['share_code']}"
    assert client.get(f"{base}/steps/1/route").json()["reason"] == "NO_ORIGIN"
    assert ask(client, base, seq=1).json()["available"]


def test_far_away_does_not_call_kakao(client, registry):  # noqa: F811
    client.trips.route, fake = service()
    _, base = at_step2(client)
    r = ask(client, base, here=(37.5547, 126.9707)).json()  # 서울역
    valid(registry, "StepRoute", r)
    assert (r["available"], r["reason"], r["legs"]) == (False, "TOO_FAR", []) and fake.calls == []


def test_only_for_the_open_step(client):  # noqa: F811
    client.trips.route, fake = service()
    _, base = at_step2(client)
    assert ask(client, base, seq=1).json()["code"] == "STEP_NOT_OPEN"
    assert ask(client, base, seq=3).json()["code"] == "STEP_LOCKED"
    assert fake.calls == []


@pytest.mark.parametrize("body", [
    {}, {"lat": 36.3}, {"lat": 91, "lng": 127}, {"lat": 36.3, "lng": 127.3, "name": "x"},
])
def test_body_is_a_position(client, body):  # noqa: F811
    client.trips.route, _ = service()
    _, base = at_step2(client)
    assert client.post(f"{base}/steps/2/route", json=body).status_code == 422
