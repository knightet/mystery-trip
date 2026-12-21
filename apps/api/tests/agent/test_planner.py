import json

from agent_io import PlanDraft

from app.agent.llm import FakeLLMClient, LLMTransportError
from app.agent.planner import PlannerPlan, check_plans, compose_plans, food_category
from app.config import rules
from tests.agent.conftest import plans_json


def test_valid_answer_gives_plan_drafts_and_separate_focus(request_normal, region_candidates):
    answer = plans_json(region_candidates, "공주", counts=4)
    client = FakeLLMClient(responses=[answer])
    res = compose_plans(request_normal, region_candidates, client=client)
    assert res.ok and res.attempts == 1
    assert len(res.plans) == 3
    assert all(isinstance(p, PlanDraft) for p in res.plans)
    assert "focus" not in res.plans[0].model_dump()
    assert res.focus == [["역사·유산"]] * 3
    assert "plan_count" not in res.unresolved  # A2에서 채움
    assert res.unresolved == []


def test_unknown_place_id_is_dropped_and_asked_again(request_normal, region_candidates):
    bad = json.loads(plans_json(region_candidates, "공주", counts=4, plans=1))
    bad["plans"][0]["stops"][0]["place_id"] = "지어낸-장소"
    good = plans_json(region_candidates, "공주", counts=4)
    client = FakeLLMClient(responses=[json.dumps(bad, ensure_ascii=False), good])
    res = compose_plans(request_normal, region_candidates, client=client)
    assert res.ok and res.attempts == 2
    assert "지어낸-장소" not in json.dumps([p.model_dump() for p in res.plans])
    assert "지어낸-장소" in client.calls[1]["user"]  # 이유를 붙여 다시 요청


def test_wrong_stop_count_region_and_duplicates_are_rejected(request_normal, region_candidates):
    wrong_count = plans_json(region_candidates, "공주", counts=3)
    wrong_region = plans_json(region_candidates, "부여", counts=4)
    dup = json.loads(plans_json(region_candidates, "공주", counts=4, plans=1))
    dup["plans"][0]["stops"][1] = dup["plans"][0]["stops"][0]
    client = FakeLLMClient(responses=[wrong_count, wrong_region, json.dumps(dup, ensure_ascii=False)])
    res = compose_plans(request_normal, region_candidates, client=client)
    assert not res.ok
    assert res.attempts == rules()["max_retries"]
    assert "두 번" in res.error


def test_schema_error_is_asked_again(request_normal, region_candidates):
    extra_field = json.loads(plans_json(region_candidates, "공주", counts=4, plans=1))
    extra_field["plans"][0]["note"] = "모르는 칸"
    bad = json.dumps(extra_field, ensure_ascii=False)
    good = plans_json(region_candidates, "공주", counts=4)
    client = FakeLLMClient(responses=[bad, good])
    res = compose_plans(request_normal, region_candidates, client=client)
    assert res.ok and res.attempts == 2
    assert "note" in client.calls[1]["user"]


def test_always_failing_gives_ok_false_not_exception(request_normal, region_candidates):
    client = FakeLLMClient(responses=["답 아님"] * 20)
    res = compose_plans(request_normal, region_candidates, client=client)
    assert not res.ok and res.plans == [] and res.error


def test_transport_failure_stops_without_more_attempts(request_normal, region_candidates):
    client = FakeLLMClient(responses=[LLMTransportError("끊김")] * 4)
    res = compose_plans(request_normal, region_candidates, client=client)
    assert not res.ok and res.attempts == 1
    assert len(client.calls) == 2  # complete_json의 재시도 1회만


def test_mixed_regions_are_refused(request_normal, sample):
    res = compose_plans(request_normal, sample.candidates, client=FakeLLMClient())
    assert not res.ok and "지역 1곳" in res.error


def _plan_without_food(candidates, counts=4) -> PlannerPlan:
    food = food_category()
    picks = [c for c in candidates if food not in c.categories][:counts]
    stops = [{"place_id": c.place_id, "stay_min": 60} for c in picks]
    return PlannerPlan(region="공주", title="식사 없음", stops=stops)


def test_check_plans_requires_meal_count_min(region_candidates):
    plan = _plan_without_food(region_candidates)
    problems = check_plans([plan], region_candidates, "공주", 4)
    assert len(problems) == 1 and food_category() in problems[0] and "0곳" in problems[0]


def test_check_plans_accepts_meal_when_enough(region_candidates):
    food = food_category()
    plain = [c for c in region_candidates if food not in c.categories][:3]
    meal = next(c for c in region_candidates if food in c.categories)
    stops = [{"place_id": c.place_id, "stay_min": 60} for c in [*plain, meal]]
    plan = PlannerPlan(region="공주", title="식사 있음", stops=stops)
    assert check_plans([plan], region_candidates, "공주", 4) == []


def test_missing_meal_is_asked_again_with_reason(request_normal, region_candidates):
    bad = json.dumps(
        {"plans": [_plan_without_food(region_candidates).model_dump(mode="json")] * 3}, ensure_ascii=False
    )
    good = plans_json(region_candidates, "공주", counts=4)
    client = FakeLLMClient(responses=[bad, good])
    res = compose_plans(request_normal, region_candidates, client=client)
    assert res.ok and res.attempts == 2
    assert food_category() in client.calls[1]["user"]
