"""식당이 아닌 같은 장소가 세 코스에 모두 들어가지 않게 (pipeline). 가짜 LLM + 가짜 도구, 네트워크·DB 없음."""

import pytest

from app.agent.llm import FakeLLMClient, LLMTransportError
from app.agent.pipeline import render_trace, run_generation
from app.agent.planner import food_category
from tests.agent.conftest import answer, plan_calls, replan_answer
from tests.agent.fake_tools import FakeTools

pytestmark = pytest.mark.usefixtures("no_quick_fix")

REGION = "공주"
REPLAN_MARK = "아래 코스가 검증에서 떨어졌다"
HIT = "이미 두 코스에 있으니 다른 장소로 바꾼다"


@pytest.fixture
def places(region_candidates):
    """(맛집·카페, 그 밖의 장소)."""
    food = food_category()
    meals = [c for c in region_candidates if food in c.categories]
    others = [c for c in region_candidates if food not in c.categories]
    assert len(meals) >= 3 and len(others) >= 10
    return meals, others


def _plan(title, picks):
    return {
        "region": REGION,
        "title": title,
        "focus": [],
        "stops": [{"place_id": c.place_id, "stay_min": 60} for c in picks],
    }


def _shared_three(places):
    """others[0]이 세 코스에 모두 있다. 둘씩은 4곳 중 2곳(0.5)까지만 겹쳐 기존 규칙은 통과한다."""
    meals, o = places
    x = o[0]
    return [
        _plan("가", [x, meals[0], o[1], o[2]]),
        _plan("나", [x, meals[0], o[3], o[4]]),
        _plan("다", [x, meals[1], o[5], o[6]]),
    ]


def _fixed(places):
    """셋째 코스를 겹치지 않게 고친 것."""
    meals, o = places
    return _plan("다 고침", [o[7], meals[1], o[5], o[6]])


def _run(request, cands, client, tools=None, **kw):
    tools = tools or FakeTools(request=request, candidates=cands)
    return run_generation(request, tools, client=client, **kw)


def _in_all(plans):
    return set.intersection(*[{s.place_id for s in p.stops} for p in plans])


def _used(run):
    return [e for e in run.log.trace if e.get("spare") == "used"]


def _assert_filled_with_spare(run):
    assert run.result.ok and run.log.reason is None and run.log.reason_ko is None
    assert run.result.failures == []
    assert len(run.result.plans) == 3
    assert len(run.result.checks) == 3 and all(c.passed for c in run.result.checks)
    used = _used(run)
    assert len(used) == 1 and used[0]["passed"] and "예비" in used[0]["note"]
    assert used[0]["title"] == "다"
    assert "예비" in render_trace(run.log.trace)


def test_third_plan_with_place_in_both_others_is_picked_again(request_normal, region_candidates, places):
    x = places[1][0]
    client = FakeLLMClient(
        responses=[answer(_shared_three(places)), replan_answer(_fixed(places), ["겹친 곳 교체"])]
    )
    run = _run(request_normal, region_candidates, client)
    assert run.result.ok and run.result.attempts == 2
    assert _in_all(run.result.plans) == set()
    assert len(plan_calls(client)) == 2
    second = client.calls[1]["user"]
    assert REPLAN_MARK in second and f"{x.name}({x.place_id})" in second and HIT in second
    held = [e for e in run.log.trace if e.get("spare") == "held"]
    assert len(held) == 1 and not held[0]["passed"] and HIT in held[0]["note"]
    assert HIT in render_trace(run.log.trace)
    assert _used(run) == [] and run.log.replan_notes == ["겹친 곳 교체"]


def test_only_meal_places_in_all_three_is_accepted(request_normal, region_candidates, places):
    meals, o = places
    plans = [_plan(t, [meals[0], o[i], o[i + 1], o[i + 2]]) for t, i in (("가", 0), ("나", 3), ("다", 6))]
    client = FakeLLMClient(responses=[answer(plans)])
    run = _run(request_normal, region_candidates, client)
    assert run.result.ok and run.result.attempts == 1 and len(plan_calls(client)) == 1
    assert _in_all(run.result.plans) == {meals[0].place_id}
    assert all("spare" not in e for e in run.log.trace)


def test_spare_fills_in_when_every_retry_is_still_shared(request_normal, region_candidates, places):
    third = _shared_three(places)[2]
    again = dict(third, title="또 겹침")
    client = FakeLLMClient(
        responses=[answer(_shared_three(places))] + [replan_answer(again, ["바꿔 봄"])] * 2
    )
    run = _run(request_normal, region_candidates, client)
    _assert_filled_with_spare(run)
    assert run.result.attempts == 3 and len(plan_calls(client)) == 3
    assert run.log.replan_notes == []  # 예비는 처음 것(다시 고르기 전)이다


def test_spare_fills_in_when_retries_fail_validation(request_normal, region_candidates, places):
    meals, o = places
    closed = _plan("떨어질 코스", [o[9], meals[1], o[5], o[6]])
    tools = FakeTools(
        request=request_normal,
        candidates=region_candidates,
        fail_places={o[9].place_id: ("HOURS", "REORDER")},
    )
    client = FakeLLMClient(
        responses=[answer(_shared_three(places))] + [replan_answer(closed, ["바꿈"])] * 2
    )
    run = _run(request_normal, region_candidates, client, tools)
    _assert_filled_with_spare(run)
    assert run.result.attempts == 3


@pytest.mark.parametrize("bad", [LLMTransportError("시간 초과"), "JSON 아님"])
def test_spare_fills_in_after_llm_error(request_normal, region_candidates, places, bad):
    client = FakeLLMClient(responses=[answer(_shared_three(places))] + [bad] * 8)
    run = _run(request_normal, region_candidates, client)
    _assert_filled_with_spare(run)


def test_spare_fills_in_when_time_is_up(request_normal, region_candidates, places):
    client = FakeLLMClient(responses=[answer(_shared_three(places))])
    run = _run(request_normal, region_candidates, client, deadline_sec=0)
    _assert_filled_with_spare(run)
    assert run.result.attempts == 1 and len(plan_calls(client)) == 1


def test_three_plans_even_when_there_is_nothing_to_swap_in(request_normal, places):
    meals, o = places
    x, f = o[0], meals[0]
    pool = [x, f, *o[1:7]]  # 4곳짜리 코스 3개가 둘씩 절반만 겹치려면 셋 다 x, f를 써야 하는 8곳
    plans = [_plan(t, [x, f, o[i], o[i + 1]]) for t, i in (("가", 1), ("나", 3), ("다", 5))]
    client = FakeLLMClient(
        responses=[answer(plans)] + [replan_answer(plans[2], ["바꿀 곳이 없음"])] * 2
    )
    run = _run(request_normal, pool, client)
    _assert_filled_with_spare(run)
    assert _in_all(run.result.plans) == {x.place_id, f.place_id}


@pytest.mark.parametrize("count", [1, 2])
def test_fewer_plans_are_not_affected(request_normal, region_candidates, places, count):
    client = FakeLLMClient(responses=[answer(_shared_three(places)[:count])])
    run = _run(request_normal, region_candidates, client, plan_count=count)
    assert run.result.ok and run.result.attempts == 1 and len(plan_calls(client)) == 1
    assert len(run.result.plans) == count
    assert [[s.place_id for s in p.stops] for p in run.result.plans] == [
        [s["place_id"] for s in p["stops"]] for p in _shared_three(places)[:count]
    ]
    assert all("spare" not in e for e in run.log.trace)
