"""태그·미션 미리 만들기 (services/ahead.py): 여행을 시작할 때 AI를 기다리지 않는다."""

import threading

import pytest
from agent_io import Mission, StepTagsMissions

from app.services.ahead import ContentAhead
from tests.test_contracts import component_validator, openapi, registry  # noqa: F401
from tests.test_trips import client, repo, start  # noqa: F401

CONTENT = [(["태그"], [])]


def test_made_ahead_is_taken_once():
    ahead = ContentAhead()
    ahead.start("g", 0, lambda: CONTENT)
    assert ahead.take("g", 1, 1) is None and ahead.take("other", 0, 1) is None
    assert ahead.take("g", 0, 1) == CONTENT
    assert ahead.take("g", 0, 1) is None  # 같은 미션 번호로 여행이 둘 생기지 않게


def test_take_waits_for_what_is_being_made():
    ahead, go, begun = ContentAhead(), threading.Event(), threading.Event()

    def make():
        begun.set()
        go.wait(5)
        return CONTENT

    ahead.start("g", 0, make)
    assert begun.wait(5)
    threading.Timer(0.05, go.set).start()
    assert ahead.take("g", 0, 5) == CONTENT


def test_failure_and_slowness_give_nothing():
    ahead, go, begun = ContentAhead(), threading.Event(), threading.Event()
    ahead.start("g", 0, lambda: 1 / 0)
    assert ahead.take("g", 0, 5) is None

    def slow():
        begun.set()
        go.wait(5)

    ahead.start("g", 1, slow)
    assert begun.wait(5)
    assert ahead.take("g", 1, 0.01) is None
    go.set()


def test_waiting_in_line_is_not_waited_for():
    ahead, go, begun = ContentAhead(workers=1), threading.Event(), threading.Event()
    ahead.start("g", 0, lambda: (begun.set(), go.wait(5)))
    assert begun.wait(5)
    ahead.start("g", 1, lambda: CONTENT)
    assert ahead.take("g", 1, 5) is None  # 바로 만드는 편이 빠르다
    go.set()


def test_old_and_surplus_are_forgotten():
    now = [0.0]
    ahead = ContentAhead(keep=2, keep_sec=10, clock=lambda: now[0])
    for i in range(3):
        ahead.start("g", i, lambda: CONTENT)
    assert ahead.take("g", 0, 1) is None and ahead.take("g", 1, 1) == CONTENT
    now[0] = 11
    assert ahead.take("g", 2, 1) is None


@pytest.fixture
def prepared(client):  # noqa: F811
    """실제 연결처럼 두 엔드포인트가 같은 통을 쓰게 한다. calls에는 AI를 부른 곳이 쌓인다."""
    from app.main import app
    from app.routes import get_generate_deps

    calls = []

    def tags_fn(steps, party, lang):
        calls.append((threading.current_thread().name, party, lang))
        return [StepTagsMissions(seq=s.seq, tags=[f"미리{s.seq}"], missions=[
            Mission(mission_id="x", type="기록", prompt="한 줄", skippable=True)]) for s in steps]

    gen = app.dependency_overrides[get_generate_deps]()
    gen.tags_fn = client.trips.tags_fn = tags_fn
    gen.ahead = client.trips.ahead = ContentAhead()
    client.gen, client.calls = gen, calls
    return client


def test_trip_uses_what_was_made_ahead(prepared, registry):  # noqa: F811
    prepared.trips.tags_fn = None  # 시작할 때는 AI를 부르지 않는다
    data = start(prepared)
    assert component_validator(registry, "TripCreateResponse").is_valid(data)
    assert data["trip"]["steps"][0]["tags"] == ["미리1"]


def test_trip_is_made_as_before_when_nothing_is_ready(prepared):
    prepared.gen.ahead = None  # 서버가 다시 켜진 것과 같다
    assert start(prepared)["trip"]["steps"][0]["tags"] == ["미리1"]
    assert len(prepared.calls) == 1


def test_live_deps_share_one_store():
    from app.routes import get_generate_deps, get_trip_deps

    assert get_generate_deps().ahead is get_trip_deps().ahead is not None
