"""다시 뽑기: 안 보여 준 지역과 장소를 먼저 준다. DB·네트워크 없음."""

import uuid
from types import SimpleNamespace

import pytest
from agent_io import PlanDraft, PlanResult, PlanStop

from app.candidates import CandidateResult
from app.reachability import Reach
from app.services import generate as g
from app.services.redraw import MAX_LOOK_BACK, Shown, read_shown
from app.services.stub_planner import stub_generate_courses
from tests.test_generate import body, client, registry, repo  # noqa: F401 (fixture)
from tests.test_reachability import ask


def row(*plans, before=None):
    return {"request": {"redraw_of": before},
            "plans": [{"region": r, "stops": [{"place_id": i} for i in ids]} for r, ids in plans]}


def test_reads_back_through_earlier_draws():
    rows = {"a": row(("제천", "12")), "b": row(("부여", "34"), ("제천", "56"), before="a")}
    shown = read_shown(rows.get, "b")
    assert shown.times("제천") == 2 and shown.times("부여") == 1 and shown.times("예산") == 0
    # 다 빼기 → 식당은 다시 넣기 → 바로 앞에 보여 준 것만 빼기 → 안 빼기
    assert [set(s) for s in shown.skips("제천", {"2", "6"})] == [set("1256"), set("15"), set("5"), set()]


def test_unknown_or_broken_records_count_as_a_first_draw():
    def broken(_):
        raise RuntimeError("DB")

    assert read_shown({}.get, "x") == read_shown({}.get, None) == read_shown(broken, "x") == Shown()
    loop = {"a": row(("제천", "1"), before="a")}
    assert len(read_shown(loop.get, "a").draws) == 1
    long = {str(n): row(("제천", "1"), before=str(n + 1)) for n in range(20)}
    assert len(read_shown(long.get, "0").draws) == MAX_LOOK_BACK


@pytest.fixture
def search(client, monkeypatch):  # noqa: F811
    """지역 이름만 있는 가짜로 _reachable을 돌린다. wide: 넓게 찾아야만 코스가 나오는 곳."""
    def run(near, far=(), wide=(), shown=None):
        def plans(tools, ok):
            left = [c.place_id for c in tools.candidates.candidates]
            stops = [PlanStop(place_id=i, stay_min=30) for i in left[:2]]
            draft = PlanDraft(region=tools.region, title="t", stops=stops) if len(stops) == 2 else None
            return [draft] * 3 if ok and draft else []

        def tools_for(snap, request, region, travel):
            places = [SimpleNamespace(place_id=f"{region}{n}", categories=[]) for n in range(4)]
            return g.CourseTools(request, region, None, CandidateResult(region, places), None,
                                 SimpleNamespace(region=region))

        monkeypatch.setattr(g, "plan_rides", lambda *a: SimpleNamespace(complete=True))
        monkeypatch.setattr(g, "build_tools", tools_for)
        monkeypatch.setattr(g, "judge", lambda data, complete: Reach(
            data.region, "EASY", "NORMAL", "", far=data.region in far))
        monkeypatch.setattr("app.services.stub_planner.stub_generate_courses",
                            lambda request, tools: PlanResult(
                                ok=True, plans=plans(tools, tools.region not in wide), attempts=1))
        monkeypatch.setattr("app.services.stub_planner.wide_courses",
                            lambda request, tools, need: plans(tools, True))
        snap = SimpleNamespace(transit_routes=None, direct_routes=None)
        return g._reachable(client.deps, ask(intensity="NORMAL"), snap, [*near, *far], shown)

    return run


def test_a_reachable_region_is_searched_wider_before_repeating_one(search):
    """12/24: 서울 09:30~19:00에 예산이 되는데도 제천 2개·부여 1개만 나왔다."""
    assert set(search(["제천", "부여", "예산"], wide=["예산"]).reach) == {"제천", "부여", "예산"}
    assert "예산" not in search(["제천", "부여", "공주", "예산"], wide=["예산"]).reach


def test_redraw_puts_new_regions_first_even_far_ones(search):
    shown = Shown(((("가", frozenset(["가0"])), ("나", frozenset(["나0"])), ("다", frozenset(["다0"]))),))
    out = search(["가", "나", "다", "라"], far=["마", "바"], shown=shown)
    assert list(out.reach)[:3] == ["라", "마", "바"]
    first = search(["가", "나", "다", "라"], far=["마", "바"])  # 처음 뽑을 때는 먼 곳을 안 쓴다
    assert not {"마", "바"} & set(first.reach)


def test_redraw_of_the_same_region_leaves_out_places_already_shown(search):
    shown = Shown((((("가"), frozenset(["가0", "가1"])),),))
    out = search(["가"], shown=shown)
    assert out.skip["가"] == {"가0", "가1"}
    assert {s.place_id for p in out.ready["가"] for s in p.stops} == {"가2", "가3"}
    every = Shown((((("가"), frozenset(["가0", "가1", "가2"])),),))
    assert search(["가"], shown=every).skip["가"] == frozenset()  # 남은 곳으로 안 되면 다시 넣는다


def test_two_regions_take_turns_for_the_extra_hat(search):
    first = Shown(((("가", frozenset()), ("가", frozenset()), ("나", frozenset())),))
    assert list(search(["가", "나"]).reach) == ["가", "나"]
    assert list(search(["가", "나"], shown=first).reach) == ["나", "가"]


def test_redraw_through_the_api(client, repo, monkeypatch):  # noqa: F811
    """AI는 이미 보여 준 장소를 받지 않고, 고른 코스는 그대로 검증을 통과한다. 모르는 번호는 무시한다."""
    monkeypatch.setenv("DEMO_REGION", "대전,부여")
    given = []

    def spy(request, tools):
        given.append((tools.region, {c.place_id for c in tools.list_candidates(request)}))
        return stub_generate_courses(request, tools)

    client.deps.pipeline = spy
    url, sent = "/api/v1/courses/generate", {**body(start="09:00"), "intensity": "RELAXED"}
    first = client.post(url, json=sent)
    assert first.status_code == 200, first.text
    gid = first.json()["generation_id"]
    options, real = [], g._reachable

    def watch(*args):
        options.append(real(*args))
        return options[-1]

    monkeypatch.setattr(g, "_reachable", watch)
    given.clear()
    again = client.post(url, json={**sent, "redraw_of": gid})
    assert again.status_code == 200, again.text
    rows = client.deps.store.rows
    assert rows[again.json()["generation_id"]]["request"]["redraw_of"] == gid
    assert all(c["passed"] for c in rows[again.json()["generation_id"]]["checks"])
    for region, ids in given:
        assert not ids & options[0].skip.get(region, frozenset())
    assert client.post(url, json={**sent, "redraw_of": str(uuid.uuid4())}).status_code == 200
    assert client.post(url, json={**sent, "redraw_of": "x"}).status_code == 422
