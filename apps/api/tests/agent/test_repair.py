"""repair(떨어진 코스를 코드로 고치기) 테스트. 가짜 도구, 네트워크·DB 없음.

장소는 한 줄 위(경도)에 놓는다. 가짜 검증은 이동(칸 차이 x 10분)과 머무는 시간의 합이
limit분을 넘으면 RETURN 실패다.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta

from agent_io import (
    Candidate,
    PlanDraft,
    PlanStop,
    TimelineItem,
    ValidationCost,
    ValidationFailure,
    ValidationResult,
)

from app.agent.llm import FakeLLMClient
from app.agent.pipeline import render_trace, run_generation
from app.agent.repair import repair_plan
from app.clock import KST
from tests.agent.conftest import answer, disjoint_plans, plan_calls
from tests.agent.fake_tools import FakeTools

FOOD = "맛집·카페"
HIST, ART, NATURE, REST = "역사·유산", "전시·예술", "자연·풍경", "쉼·힐링"
START = datetime(2026, 12, 23, 10, 0, tzinfo=KST)


def cand(pid, x, cat, *, stay=60, indoor=False, hidden=1, name=None):
    return Candidate(
        place_id=pid, name=name or f"장소{pid}", region="공주", categories=[cat], hidden_level=hidden,
        indoor=indoor, local_shop=False, stay_min=stay, fee_adult=0, lat=36.3, lng=127.0 + x * 0.01,
        open_windows=[], always_open=True, score=1.0,
    )


class Clock:
    def __init__(self, cands, limit, closed=()):
        self.by = {c.place_id: c for c in cands}
        self.limit, self.closed, self.calls = limit, set(closed), 0

    def __call__(self, plan):
        self.calls += 1
        at, timeline, fails, prev = START, [], [], None
        for s in plan.stops:
            if prev is not None:
                gap = abs(self.by[prev].lng - self.by[s.place_id].lng) * 100
                end = at + timedelta(minutes=round(gap * 10))
                timeline.append(TimelineItem(kind="MOVE", from_id=prev, to_id=s.place_id, mode="walk",
                                             start_at=at, end_at=end, is_estimate=True))
                at = end
            end = at + timedelta(minutes=s.stay_min)
            timeline.append(TimelineItem(kind="STAY", place_id=s.place_id, start_at=at, end_at=end,
                                         is_estimate=False))
            at, prev = end, s.place_id
            if s.place_id in self.closed:
                fails.append(ValidationFailure(rule="CLOSED", place_id=s.place_id, message_ko="휴무",
                                               fix_hint="REPLACE_PLACE"))
        if at > START + timedelta(minutes=self.limit):
            fails.append(ValidationFailure(rule="RETURN", place_id=None, message_ko="귀가 시각을 넘김",
                                           fix_hint="SHORTEN_STAY"))
        return ValidationResult(
            passed=not fails, failures=fails, timeline=timeline,
            cost=ValidationCost(transit=0, admission=0, food_estimate=0, total=0, is_estimate=True),
            leave_last_place_by=at, return_alert_at=at,
        )


def draft(*stops):
    return PlanDraft(region="공주", title="t", stops=[PlanStop(place_id=p, stay_min=m) for p, m in stops])


def fix(cands, plan, clock, **kw):
    check = clock(plan)
    assert not check.passed
    return repair_plan(plan, check, {c.place_id: c for c in cands}, clock, "NORMAL", **kw)


BASE = [cand("a", 0, HIST, indoor=True), cand("f", 1, FOOD), cand("b", 2, NATURE, hidden=2),
        cand("c", 3, ART)]


def ids(plan):
    return {s.place_id for s in plan.stops}


def test_shortening_the_stays_comes_first():
    cands = [*BASE, cand("x", 1.5, ART)]
    got = fix(cands, draft(("a", 75), ("f", 40), ("b", 75), ("c", 75)), Clock(cands, 260))
    assert got.check.passed and ids(got.plan) == {"a", "f", "b", "c"}
    assert {s.place_id: s.stay_min for s in got.plan.stops} == {"a": 60, "f": 40, "b": 60, "c": 60}
    assert "머무는 시간" in got.changes[0]


def test_far_place_is_swapped_for_a_near_one_of_the_same_kind():
    far = cand("far", 30, ART)
    cands = [*BASE[:3], far, cand("near", 3, ART), cand("other", 2.5, REST)]
    got = fix(cands, draft(("a", 60), ("f", 60), ("b", 60), ("far", 60)), Clock(cands, 300))
    assert got.check.passed and ids(got.plan) == {"a", "f", "b", "near"}
    assert "장소far" in got.changes[0] and "장소near" in got.changes[0] and len(got.changes) == 1


def test_two_places_at_most_half_of_the_course():
    cands = [cand("a", 0, HIST, indoor=True), cand("f", 1, FOOD), cand("p", 30, NATURE, hidden=2),
             cand("q", -30, ART), cand("n1", 2, NATURE, hidden=2), cand("n2", 3, ART)]
    got = fix(cands, draft(("a", 60), ("f", 60), ("p", 60), ("q", 60)), Clock(cands, 300))
    assert got.check.passed and ids(got.plan) == {"a", "f", "n1", "n2"} and len(got.changes) == 2
    three = [cand("a", 0, HIST), cand("f", 40, FOOD), cand("p", -40, NATURE), cand("n1", 1, NATURE),
             cand("g", 0.5, FOOD)]
    assert fix(three, draft(("p", 60), ("a", 60), ("f", 60)), Clock(three, 220)) is None  # 3곳이면 한 곳까지


def test_closed_place_is_the_one_replaced():
    cands = [*BASE, cand("x", 0.5, HIST, indoor=True), cand("y", 2.5, ART)]
    got = fix(cands, draft(("a", 60), ("f", 60), ("b", 60), ("c", 60)), Clock(cands, 400, closed=["a"]))
    assert got.check.passed and ids(got.plan) == {"x", "f", "b", "c"}


def test_course_rules_are_kept():
    """식당은 식당끼리, 하나뿐인 실내는 실내로, 야경·다른 코스의 장소는 넣지 않는다."""
    plan = draft(("a", 60), ("f", 60), ("b", 60), ("c", 60))
    outdoor = [*BASE, cand("x", 0.5, HIST)]
    assert fix(outdoor, plan, Clock(outdoor, 400, closed=["a"])) is None
    night = [*BASE, cand("n", 0.5, HIST, indoor=True, name="공산성 야경")]
    assert fix(night, plan, Clock(night, 400, closed=["a"])) is None
    used = [*BASE, cand("x", 0.5, HIST, indoor=True)]
    assert fix(used, plan, Clock(used, 400, closed=["a"]), avoid_ids=frozenset({"x"})) is None
    meal = [*BASE, cand("x", 1, REST), cand("g", 1.2, FOOD)]
    got = fix(meal, plan, Clock(meal, 400, closed=["f"]))
    assert ids(got.plan) == {"a", "g", "b", "c"}


def test_errors_and_deadline_give_none():
    cands = [*BASE, cand("x", 0.5, HIST, indoor=True)]
    clock = Clock(cands, 400, closed=["a"])
    plan = draft(("a", 60), ("f", 60), ("b", 60), ("c", 60))
    assert fix(cands, plan, clock, deadline=time.monotonic() - 1) is None

    def broken(_):
        raise RuntimeError("검증 오류")

    assert repair_plan(plan, clock(plan), clock.by, broken, "NORMAL") is None


def test_pipeline_repairs_without_asking_the_ai_again(request_monday, region_candidates):
    """떨어진 안을 같은 라운드에서 고치고, 초안의 실패와 고친 코스가 trace에 둘 다 남는다."""
    closed = region_candidates[0].place_id
    first = disjoint_plans(region_candidates, "공주", 4, plans=1)
    assert closed in {s["place_id"] for s in first[0]["stops"]}

    def go(**kw):
        client = FakeLLMClient(responses=[answer(first)])
        t = FakeTools(request=request_monday, candidates=region_candidates, closed_on={"월": {closed}})
        return run_generation(request_monday, t, client=client, plan_count=1, **kw), client

    run, client = go()
    assert run.result.ok and run.result.attempts == 1 and len(plan_calls(client)) == 1
    assert closed not in ids(run.result.plans[0]) and run.result.checks[0].passed
    kinds = [(e["kind"], e["passed"]) for e in run.log.trace]
    assert kinds == [("compose", False), ("repair", True)]
    assert run.log.replan_notes and "휴무" in run.log.replan_notes[0]
    assert "코드로 고친 코스" in render_trace(run.log.trace)
    off, client = go(quick_repair=False)
    assert len(plan_calls(client)) > 1 or not off.result.ok


def _drafts(items):
    return [draft(*((s["place_id"], s["stay_min"]) for s in i["stops"])) for i in items]


def test_ready_course_is_used_instead_of_asking_again(request_monday, region_candidates):
    """고쳐도 안 되면 AI에 다시 묻지 않고 서버가 찾아 둔 코스를 쓴다. 검증에서 떨어지는 것은 건너뛴다."""
    closed = region_candidates[0].place_id
    first = disjoint_plans(region_candidates, "공주", 4, plans=1)
    good = _drafts(disjoint_plans(region_candidates, "공주", 4, plans=1, start=5))[0]
    unknown = draft(("모르는-장소", 60), ("또-모름", 60), ("x", 60), ("y", 60))

    def go(ready):
        client = FakeLLMClient(responses=[answer(first)])
        t = FakeTools(request=request_monday, candidates=region_candidates, closed_on={"월": {closed}})
        run = run_generation(request_monday, t, client=client, plan_count=1, quick_repair=False, ready=ready)
        return run, len(plan_calls(client))

    run, calls = go([unknown, *_drafts(first), good])
    assert run.result.ok and run.result.attempts == 1 and calls == 1
    assert ids(run.result.plans[0]) == ids(good) and run.result.checks[0].passed
    assert [(e["kind"], e["passed"]) for e in run.log.trace] == [("compose", False), ("ready", True)]
    assert "미리 찾아 둔 코스" in render_trace(run.log.trace)
    for nothing in (None, [], [unknown, *_drafts(first)]):  # 쓸 것이 없으면 전처럼 AI에 다시 묻는다
        assert go(nothing)[1] > 1


def test_ready_courses_do_not_repeat(request_monday, region_candidates):
    """한 지역에서 여러 개를 채울 때 찾아 둔 같은 코스를 두 번 넣지 않는다."""
    shut = {c.place_id for c in region_candidates[:1]}
    bad = disjoint_plans(region_candidates, "공주", 4, plans=1)[0]
    drafts = [dict(bad, title=f"떨어질 코스 {i}") for i in range(2)]
    a, b = _drafts(disjoint_plans(region_candidates, "공주", 4, plans=2, start=1))
    client = FakeLLMClient(responses=[answer(drafts)])
    t = FakeTools(request=request_monday, candidates=region_candidates, closed_on={"월": shut})
    run = run_generation(
        request_monday, t, client=client, plan_count=2, quick_repair=False, ready=[a, a, b]
    )
    assert run.result.ok and len(plan_calls(client)) == 1
    assert [ids(p) for p in run.result.plans] == [ids(a), ids(b)]
