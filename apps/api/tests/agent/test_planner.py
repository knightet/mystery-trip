import json

from agent_io import PlanDraft

from app.agent.llm import FakeLLMClient, LLMTransportError
from app.agent.planner import compose_plans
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
    assert "sunset_time" in res.unresolved  # 값 출처가 없어 비워 둠 (보고 사항)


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
