"""quick_fix(떨어진 코스의 장소 한 곳 바꾸기) 테스트. 가짜 LLM·가짜 도구, 네트워크·DB 없음."""

from __future__ import annotations

import itertools

from agent_io import PlanDraft, PlanStop, ValidationFailure

from app.agent import quick_fix as qf
from app.agent.llm import FakeLLMClient
from app.agent.pipeline import overlap_ratio, render_trace, run_generation
from app.agent.planner import food_category
from app.config import load, rules
from tests.agent.conftest import answer, disjoint_plans, plan_calls, replan_answer
from tests.agent.fake_tools import FakeTools
from tests.agent.test_route_order import ART, FOOD, HIST, NATURE, LineTools, cand

REGION = "공주"
COUNT = 4  # NORMAL


def _run(request, tools, *answers, **kw):
    client = FakeLLMClient(list(answers))
    return run_generation(request, tools, client=client, **kw), client


def _plan(picks, stay: int = 60) -> PlanDraft:
    stops = [PlanStop(place_id=c.place_id, stay_min=stay) for c in picks]
    return PlanDraft(region=REGION, title="초안", stops=stops)


def _fix(plan, tools, cands, **kw):
    args = {"intensity": "NORMAL", "sunset": "17:30", "keeps_short_stay": True, **kw}
    by_id = {c.place_id: c for c in cands}
    return qf.quick_fix(plan, tools.validate_plan(plan), by_id, tools.validate_plan, **args)


def test_one_swap_passes_without_asking_the_llm_again(request_normal, region_candidates):
    drafts = disjoint_plans(region_candidates, REGION, COUNT)
    bad = drafts[0]["stops"][1]["place_id"]
    tools = FakeTools(request_normal, region_candidates, fail_places={bad: ("CLOSED", "REPLACE_PLACE")})

    run, client = _run(request_normal, tools, answer(drafts))

    assert run.result.ok and run.result.attempts == 1
    assert len(plan_calls(client)) == 1 and run.log.llm_calls == 1
    entry = next(t for t in run.log.trace if t["kind"] == "fix")
    assert entry["passed"] and entry["replaced_from"] == drafts[0]["title"]
    assert entry["fix"]["removed"]["place_id"] == bad and entry["fix"]["rules"] == ["CLOSED"]
    assert entry["fix"]["reasons"] and entry["changes"]
    assert not any(t["kind"] == "replan" for t in run.log.trace) and run.log.replan_notes == []
    assert "코드가 한 곳 바꾼 코스" in render_trace(run.log.trace)
    # 나머지 장소는 AI가 고른 그대로
    before = [s["place_id"] for s in drafts[0]["stops"]]
    after = [s["place_id"] for s in entry["stops"]]
    assert [a for a, b in zip(after, before, strict=True) if a != b] == [entry["fix"]["added"]["place_id"]]


def test_unfixable_plan_goes_to_the_llm(request_normal, region_candidates):
    drafts = disjoint_plans(region_candidates, REGION, COUNT)
    two = [s["place_id"] for s in drafts[0]["stops"][:2]]  # 한 곳만 바꿔서는 안 풀린다
    tools = FakeTools(
        request_normal, region_candidates, fail_places={p: ("CLOSED", "REPLACE_PLACE") for p in two}
    )
    used = {s["place_id"] for d in drafts for s in d["stops"]}
    food = food_category()
    spare = [c.place_id for c in region_candidates if c.place_id not in used and food not in c.categories]
    redo = {**drafts[0], "stops": [dict(s) for s in drafts[0]["stops"]]}
    for stop, pid in zip(redo["stops"][:2], spare, strict=False):
        stop["place_id"] = pid

    run, client = _run(request_normal, tools, answer(drafts), *[replan_answer(redo)] * 4)

    assert len(plan_calls(client)) >= 2
    assert any(t["kind"] == "replan" for t in run.log.trace)
    assert not any(t["kind"] == "fix" for t in run.log.trace)


def test_food_is_swapped_only_with_food_and_stay_stays_in_range(request_normal, region_candidates):
    food = food_category()
    meal = next(c for c in region_candidates if food in c.categories)
    others = [c for c in region_candidates if food not in c.categories][:3]
    plan = _plan([*others, meal], stay=500)
    closed = {meal.place_id: ("CLOSED", "REPLACE_PLACE")}
    tools = FakeTools(request_normal, region_candidates, fail_places=closed)

    fixed = _fix(plan, tools, region_candidates)

    by_id = {c.place_id: c for c in region_candidates}
    added = by_id[fixed.info["added"]["place_id"]]
    assert food in added.categories
    assert sum(food in by_id[s.place_id].categories for s in fixed.plan.stops) == 1
    row = next(r for r in load("intensity.json")["intensities"] if r["code"] == "NORMAL")
    stay = fixed.plan.stops[-1].stay_min
    assert stay == added.stay_min if added.stay_min < row["stay_min_low"] else stay <= row["stay_min_high"]


def test_night_view_place_is_only_put_last_and_after_sunset(request_normal, region_candidates):
    picks = disjoint_plans(region_candidates, REGION, COUNT, plans=1)[0]["stops"]
    by_id = {c.place_id: c for c in region_candidates}
    used = [by_id[s["place_id"]] for s in picks]
    night = [
        c.model_copy(update={"name": f"야경 {c.name}"}) if c not in used else c for c in region_candidates
    ]  # 바꿔 넣을 후보가 모두 야경
    tools = FakeTools(request_normal, night, fail_places={used[0].place_id: ("CLOSED", "REPLACE_PLACE")})

    assert _fix(_plan(used), tools, night) is None  # 첫 자리에는 야경을 넣지 않는다

    tools = FakeTools(request_normal, night, fail_places={used[-1].place_id: ("CLOSED", "REPLACE_PLACE")})
    assert _fix(_plan(used), tools, night, sunset="23:59") is None  # 일몰 전 도착이면 넣지 않는다
    assert _fix(_plan(used), tools, night, sunset="00:00") is not None


def test_time_limit_stops_the_search(monkeypatch, request_normal, region_candidates):
    picks = region_candidates[:COUNT]
    tools = FakeTools(request_normal, region_candidates, fail_all=("RETURN", "SHORTEN_STAY"))
    plan = _plan(picks)
    check = tools.validate_plan(plan)
    tools.validated.clear()
    clock = itertools.count()  # 시계를 볼 때마다 0.2초씩 흐른다
    monkeypatch.setattr(qf.time, "monotonic", lambda: next(clock) * 0.2)

    got = qf.quick_fix(
        plan, check, {c.place_id: c for c in region_candidates}, tools.validate_plan,
        intensity="NORMAL", sunset="17:30", keeps_short_stay=True,
    )

    assert got is None
    assert 1 <= len(tools.validated) <= 3
    assert qf.TIME_LIMIT_SEC <= 1.0


def test_past_deadline_checks_nothing(request_normal, region_candidates):
    tools = FakeTools(request_normal, region_candidates, fail_all=("RETURN", "SHORTEN_STAY"))

    assert _fix(_plan(region_candidates[:COUNT]), tools, region_candidates, deadline=0.0) is None
    assert len(tools.validated) == 1  # 떨어진 것을 만든 검사 하나뿐


def test_validator_error_does_not_stop_generation(request_normal, region_candidates):
    drafts = disjoint_plans(region_candidates, REGION, COUNT)
    bad = drafts[1]["stops"][0]["place_id"]  # 식당이 아닌 곳 (바꿀 후보가 많다)

    drafted = [{s["place_id"] for s in d["stops"]} for d in drafts]
    broke: list[PlanDraft] = []

    class Breaks(FakeTools):
        def validate_plan(self, plan):
            swapped = {s.place_id for s in plan.stops} not in drafted
            if swapped and len(broke) < 3:  # 한 곳 바꾼 코스의 처음 세 번은 검증기가 죽는다
                broke.append(plan)
                raise RuntimeError("검증기 오류")
            return super().validate_plan(plan)

    tools = Breaks(request_normal, region_candidates, fail_places={bad: ("CLOSED", "REPLACE_PLACE")})

    run, _ = _run(request_normal, tools, answer(drafts))

    assert len(broke) == 3 and run.result.ok


def test_swap_keeps_the_overlap_rules(request_normal, region_candidates):
    drafts = disjoint_plans(region_candidates, REGION, COUNT)
    bad = drafts[0]["stops"][1]["place_id"]
    tools = FakeTools(request_normal, region_candidates, fail_places={bad: ("CLOSED", "REPLACE_PLACE")})

    run, _ = _run(request_normal, tools, answer(drafts))

    plans = run.result.plans
    assert len(plans) == 3
    limit = rules()["max_overlap_ratio"]
    assert all(overlap_ratio(a, b) <= limit for i, a in enumerate(plans) for b in plans[i + 1 :])
    food = {c.place_id for c in region_candidates if food_category() in c.categories}
    assert not set.intersection(*[{s.place_id for s in p.stops} for p in plans]) - food


def test_rejected_by_overlap_means_no_fix(request_normal, region_candidates):
    picks = region_candidates[:COUNT]
    closed = {picks[0].place_id: ("CLOSED", "REPLACE_PLACE")}
    tools = FakeTools(request_normal, region_candidates, fail_places=closed)

    assert _fix(_plan(picks), tools, region_candidates, allowed=lambda _: False) is None
    assert len(tools.validated) == 1


# ---------- 살린 코스의 방문 순서와 마지막 장소 (장소를 한 줄 위에 놓는 가짜 도구) ----------


class ClosedLineTools(LineTools):
    """LineTools(이동 시간 = 칸 차이 x 10분, 뒤로 가면 5분 더)에 후보 목록과 휴무 장소를 더한 것."""

    def __init__(self, places: dict[str, tuple[float, str]], closed: str):
        cands = {pid: cand(pid, x, category) for pid, (x, category) in places.items()}
        super().__init__(cands, {pid: x for pid, (x, _) in places.items()})
        self.closed = closed

    def list_candidates(self, request):
        return list(self.cands.values())

    def validate_plan(self, plan):
        result = super().validate_plan(plan)
        if self.closed not in [s.place_id for s in plan.stops]:
            return result
        failure = ValidationFailure(
            rule="CLOSED", place_id=self.closed, message_ko="휴무다", fix_hint="REPLACE_PLACE"
        )
        return result.model_copy(update={"passed": False, "failures": [failure]})


def _line_draft(title: str, ids: str) -> dict:
    stops = [{"place_id": p, "stay_min": 60} for p in ids.split()]
    return {"region": REGION, "title": title, "focus": [HIST], "stops": stops}


def _order(plan) -> list[str]:
    return [s.place_id for s in plan.stops]


# b가 휴무. 같은 카테고리인 x로 바꾸면 x가 a보다 뒤(왼쪽)에 있어 x → a 순서가 덜 움직인다
ORDER_PLACES = {"a": (0, HIST), "b": (1, ART), "c": (2, NATURE), "f": (3, FOOD), "x": (-1, ART)}


def test_fixed_course_gets_its_visit_order_compared_again(request_normal):
    tools = ClosedLineTools(ORDER_PLACES, closed="b")

    run, _ = _run(request_normal, tools, answer([_line_draft("초안", "a b c f")]), plan_count=1)

    assert _order(run.result.plans[0]) == ["x", "a", "c", "f"]
    entry = next(t for t in run.log.trace if t["kind"] == "fix")
    assert entry["reorder"]["after_move_min"] < entry["reorder"]["before_move_min"]


# 첫 코스는 k에서 끝난다. 둘째 코스의 마지막 L이 휴무이고, 가장 가까운 같은 카테고리 후보가 k다
LAST_PLACES = {
    "g": (1.2, HIST), "h": (1.5, ART), "e": (1.8, FOOD), "k": (2.1, NATURE),
    "a": (0, HIST), "b": (1, ART), "f": (2, FOOD), "L": (3, NATURE), "z": (9, NATURE),
}


def test_swapped_last_place_differs_from_other_courses(request_normal):
    tools = ClosedLineTools(LAST_PLACES, closed="L")
    drafts = [_line_draft("첫째", "g h e k"), _line_draft("둘째", "a b f L")]

    run, _ = _run(request_normal, tools, answer(drafts), plan_count=2)

    assert any(t["kind"] == "fix" for t in run.log.trace)
    first, second = run.result.plans
    assert _order(first)[-1] != _order(second)[-1]


def test_new_order_that_fails_the_sunset_check_is_dropped(monkeypatch, request_normal):
    """야경 장소가 마지막. 덜 움직이는 순서는 그곳에 15분 일찍 닿아 일몰 전이 되므로 쓰지 않는다."""
    tools = ClosedLineTools(ORDER_PLACES, closed="b")
    tools.cands["f"] = tools.cands["f"].model_copy(update={"name": "야경 f"})
    monkeypatch.setattr("app.agent.pipeline.sunset_time", lambda _: "14:20")

    run, _ = _run(request_normal, tools, answer([_line_draft("초안", "a b c f")]), plan_count=1)

    assert _order(run.result.plans[0]) == ["a", "x", "c", "f"]
    assert "reorder" not in next(t for t in run.log.trace if t["kind"] == "fix")


def test_no_fix_when_only_another_courses_last_place_would_fit(request_normal):
    places = {pid: LAST_PLACES[pid] for pid in ("a", "b", "f", "L", "k")}  # 바꿔 넣을 곳은 k뿐
    tools = ClosedLineTools(places, closed="L")
    plan = PlanDraft.model_validate(
        {"region": REGION, "title": "둘째", "stops": _line_draft("둘째", "a b f L")["stops"]}
    )
    args = {"intensity": "NORMAL", "sunset": "17:30", "keeps_short_stay": True}
    check = tools.validate_plan(plan)

    free = qf.quick_fix(plan, check, tools.cands, tools.validate_plan, **args)
    taken = qf.quick_fix(
        plan, check, tools.cands, tools.validate_plan, kept_last_ids=frozenset({"k"}), **args
    )

    assert free is not None and taken is None
