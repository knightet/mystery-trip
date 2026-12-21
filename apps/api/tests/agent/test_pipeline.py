"""pipeline(A2) 테스트. 가짜 LLM + 가짜 도구, 네트워크·DB 없음."""

import inspect
import json

from agent_io import AgentTools, PlanResult

from app.agent.llm import FakeLLMClient, LLMTransportError
from app.agent.pipeline import (
    LLM_UNAVAILABLE,
    NO_PASS,
    POOL_TOO_SMALL,
    TIMEOUT,
    generate_courses,
    overlap_ratio,
    run_generation,
)
from app.agent.prompt import PROMPT_VERSION
from app.config import rules
from tests.agent.conftest import answer, disjoint_plans
from tests.agent.fake_tools import FakeTools

REGION = "공주"
COUNT = 4  # NORMAL 장소 수


def tools_for(request, cands, **kw):
    return FakeTools(request=request, candidates=cands, **kw)


def test_pass_flow_returns_three_plans_and_log(request_normal, region_candidates, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "fake")
    t = tools_for(request_normal, region_candidates)
    client = FakeLLMClient(responses=[answer(disjoint_plans(region_candidates, REGION, COUNT))])
    run = run_generation(request_normal, t, client=client)
    r, log = run.result, run.log
    assert isinstance(r, PlanResult)
    assert r.ok and r.attempts == 1 and len(r.plans) == 3 and len(r.checks) == 3 and r.failures == []
    assert all(c.passed for c in r.checks)
    assert log.llm_calls == 1 and log.reason is None
    assert log.model == "fake" and log.prompt_version == PROMPT_VERSION and log.seed == request_normal.seed
    assert sorted(log.candidates) == sorted(c.place_id for c in region_candidates)  # 순서는 seed로 섞임
    assert log.conditions["weekday"] == "수" and log.conditions["place_count"] == COUNT
    assert log.conditions["region"] == REGION
    assert "plan_count" not in log.unresolved


def test_unknown_place_id_asks_again_and_never_reaches_validator(request_normal, region_candidates):
    bad = disjoint_plans(region_candidates, REGION, COUNT)
    bad[0]["stops"][0]["place_id"] = "지어낸-장소"
    good = disjoint_plans(region_candidates, REGION, COUNT)
    client = FakeLLMClient(responses=[answer(bad), answer(good)])
    t = tools_for(request_normal, region_candidates)
    run = run_generation(request_normal, t, client=client)
    assert run.result.ok and run.result.attempts == 1  # 검증 라운드는 1
    assert run.log.llm_calls == 2  # 형식 재요청 포함
    assert "지어낸-장소" in client.calls[1]["user"]
    assert all(s.place_id != "지어낸-장소" for p in t.validated for s in p.stops)


def test_monday_closure_is_recombined_with_failure_reason(request_monday, region_candidates):
    closed = region_candidates[0].place_id
    t = tools_for(request_monday, region_candidates, closed_on={"월": {closed}})
    first = disjoint_plans(region_candidates, REGION, COUNT)  # 첫 안이 휴무 장소를 포함
    redo = disjoint_plans(region_candidates, REGION, COUNT, plans=1, start=11)  # 휴무 장소(0번) 제외
    client = FakeLLMClient(responses=[answer(first), answer(redo)])
    run = run_generation(request_monday, t, client=client)
    assert run.result.ok and run.result.attempts == 2 and len(run.result.plans) == 3
    second_user = client.calls[1]["user"]
    assert "월요일 휴무" in second_user or "월요일 휴무다" in second_user
    assert "CLOSED" in second_user and "다른 후보로 바꾼다" in second_user
    assert closed not in {s.place_id for p in run.result.plans for s in p.stops}
    assert run.log.llm_calls == 2


def test_three_rounds_without_enough_passes_gives_ok_false(request_monday, region_candidates):
    closed = {c.place_id for c in region_candidates[:4]}
    t = tools_for(request_monday, region_candidates, closed_on={"월": closed})
    same = answer(disjoint_plans(region_candidates, REGION, COUNT))
    # 매 라운드 휴무 장소 코스를 다시 내는 LLM
    client = FakeLLMClient(responder=lambda s, u: same)
    run = run_generation(request_monday, t, client=client)
    r = run.result
    assert not r.ok and r.attempts == int(rules()["max_retries"])
    assert len(r.plans) == 2 and len(r.checks) == 2  # 2장만 통과
    assert r.failures and not r.failures[0].passed
    assert run.log.reason == NO_PASS and "2개" in run.log.reason_ko


def test_small_pool_makes_no_llm_call(request_normal, region_candidates):
    few = region_candidates[:2]
    client = FakeLLMClient()
    run = run_generation(request_normal, tools_for(request_normal, few), client=client)
    assert not run.result.ok and run.result.plans == [] and client.calls == []
    assert run.log.reason == POOL_TOO_SMALL and "장소 풀이 작아서" in run.log.reason_ko


def test_overlapping_and_duplicate_plans_are_not_kept(request_normal, region_candidates):
    base = disjoint_plans(region_candidates, REGION, COUNT, plans=1)[0]
    dup = dict(base, title="같은 구성")  # 같은 장소 집합
    near = json.loads(json.dumps(base))
    near["title"] = "거의 같은 구성"
    near["stops"][3] = {"place_id": region_candidates[12].place_id, "stay_min": 60}  # 3/4 겹침
    others = disjoint_plans(region_candidates, REGION, COUNT, plans=2, start=4)
    first = answer([base, dup, near])
    second = answer(others)
    client = FakeLLMClient(responses=[first, second])
    run = run_generation(request_normal, tools_for(request_normal, region_candidates), client=client)
    assert run.result.ok and run.result.attempts == 2
    plans = run.result.plans
    limit = rules()["max_overlap_ratio"]
    assert all(overlap_ratio(a, b) <= limit for i, a in enumerate(plans) for b in plans[i + 1 :])
    assert "너무 겹친다" in client.calls[1]["user"]


def test_llm_not_configured_stops_immediately(request_normal, region_candidates, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "some-real-model")  # 제공자 미연결 → config 오류
    run = run_generation(request_normal, tools_for(request_normal, region_candidates))
    assert not run.result.ok and run.result.attempts == 1 and run.log.llm_calls == 1
    assert run.log.reason == LLM_UNAVAILABLE


def test_transport_failure_stops_immediately(request_normal, region_candidates):
    client = FakeLLMClient(responses=[LLMTransportError("시간 초과")] * 4)
    run = run_generation(request_normal, tools_for(request_normal, region_candidates), client=client)
    assert not run.result.ok and run.log.reason == LLM_UNAVAILABLE and run.result.attempts == 1


def test_different_answers_give_different_plans_and_seed_is_logged(request_normal, region_candidates):
    a = run_generation(
        request_normal.model_copy(update={"seed": 1}),
        tools_for(request_normal, region_candidates),
        client=FakeLLMClient(responses=[answer(disjoint_plans(region_candidates, REGION, COUNT, start=0))]),
    )
    b = run_generation(
        request_normal.model_copy(update={"seed": 2}),
        tools_for(request_normal, region_candidates),
        client=FakeLLMClient(responses=[answer(disjoint_plans(region_candidates, REGION, COUNT, start=3))]),
    )
    assert (a.log.seed, b.log.seed) == (1, 2)
    assert [[s.place_id for s in p.stops] for p in a.result.plans] != [
        [s.place_id for s in p.stops] for p in b.result.plans
    ]


def test_tool_exception_only_skips_that_plan(request_normal, region_candidates):
    class Flaky(FakeTools):
        def validate_plan(self, plan):
            if plan.title == "조합 0-0":
                raise RuntimeError("검증기 오류")
            return super().validate_plan(plan)

    t = Flaky(request=request_normal, candidates=region_candidates)
    first = disjoint_plans(region_candidates, REGION, COUNT)
    redo = disjoint_plans(region_candidates, REGION, COUNT, plans=1, start=12)
    client = FakeLLMClient(responses=[answer(first), answer(redo)])
    run = run_generation(request_normal, t, client=client)
    assert run.result.ok and run.result.attempts == 2


def test_generate_courses_returns_plan_result(request_normal, region_candidates):
    client = FakeLLMClient(responses=[answer(disjoint_plans(region_candidates, REGION, COUNT))])
    r = generate_courses(request_normal, tools_for(request_normal, region_candidates), client=client)
    assert isinstance(r, PlanResult) and r.ok


def test_fake_tools_match_real_tools_signature():
    """fake_tools는 app.services.tools.CourseTools(B7)·agent_io.AgentTools와 이름·인자가 같다."""
    from app.services.tools import CourseTools

    names = [n for n in vars(AgentTools) if not n.startswith("_")]
    assert set(names) == {"list_candidates", "get_travel", "validate_plan"}
    for n in names:
        real = list(inspect.signature(getattr(CourseTools, n)).parameters)
        fake = list(inspect.signature(getattr(FakeTools, n)).parameters)
        assert fake == real, n


def test_server_loads_real_pipeline(monkeypatch):
    # 서버는 LLM_MODEL·LLM_API_KEY가 있을 때만 이 파이프라인을 쓴다 (#38 안전장치)
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_API_KEY", "x")
    from app.services.generate import load_pipeline

    fn, name = load_pipeline()
    assert name == "agent" and fn is generate_courses


def test_failures_are_kept_when_a_later_round_has_no_validation(request_monday, region_candidates):
    """1라운드 검증 실패 이유는, 2라운드가 형식 오류만 내도 지워지지 않는다."""
    closed = {c.place_id for c in region_candidates[:4]}
    t = tools_for(request_monday, region_candidates, closed_on={"월": closed})
    first = answer(disjoint_plans(region_candidates, REGION, COUNT))
    client = FakeLLMClient(responses=[first] + ["JSON 아님"] * 6)
    run = run_generation(request_monday, t, client=client)
    assert not run.result.ok and run.result.attempts == int(rules()["max_retries"])
    assert len(run.result.failures) == 1 and run.result.failures[0].failures[0].rule == "CLOSED"


def test_deadline_stops_before_next_round_with_timeout_reason(request_monday, region_candidates):
    closed = {c.place_id for c in region_candidates[:4]}
    t = tools_for(request_monday, region_candidates, closed_on={"월": closed})
    same = answer(disjoint_plans(region_candidates, REGION, COUNT))
    client = FakeLLMClient(responder=lambda s, u: same)
    run = run_generation(request_monday, t, client=client, deadline_sec=0)
    assert run.result.attempts == 1 and len(client.calls) == 1  # 첫 라운드는 항상 한다
    assert not run.result.ok and run.log.reason == TIMEOUT
    assert run.result.failures  # 첫 라운드 실패 이유는 남는다


def test_next_round_is_skipped_when_remaining_time_is_shorter_than_longest_round(
    request_monday, region_candidates, monkeypatch
):
    """남은 시간이 지금까지 가장 긴 라운드보다 짧으면 다음 라운드를 시작하지 않는다."""
    import app.agent.pipeline as pl

    clock = {"t": 0.0}
    monkeypatch.setattr(pl.time, "monotonic", lambda: clock["t"])
    closed = {c.place_id for c in region_candidates[:4]}
    t = tools_for(request_monday, region_candidates, closed_on={"월": closed})
    same = answer(disjoint_plans(region_candidates, REGION, COUNT))

    def slow(system, user):
        clock["t"] += 20.0  # 한 라운드에 20초
        return same

    run = run_generation(request_monday, t, client=FakeLLMClient(responder=slow), deadline_sec=50)
    # 1라운드 후 남은 30초 > 20초 → 2라운드 진행, 2라운드 후 남은 10초 < 20초 → 중단
    assert run.result.attempts == 2 and run.log.reason == TIMEOUT
