"""pipeline(A2) 테스트. 가짜 LLM + 가짜 도구, 네트워크·DB 없음."""

import inspect
import json

import pytest
from agent_io import AgentTools, PlanDraft, PlanResult, PlanStop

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
from tests.agent.conftest import answer, disjoint_plans, plan_calls, replan_answer
from tests.agent.fake_tools import FakeTools

pytestmark = pytest.mark.usefixtures("no_quick_fix")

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
    redo = disjoint_plans(region_candidates, REGION, COUNT, plans=1, start=11)[0]  # 휴무 장소(0번) 제외
    note = "월요일 휴관이라 교체"
    client = FakeLLMClient(responses=[answer(first), replan_answer(redo, [note])])
    run = run_generation(request_monday, t, client=client)
    assert run.result.ok and run.result.attempts == 2 and len(run.result.plans) == 3
    second_user = client.calls[1]["user"]
    assert "월요일 휴무" in second_user and "CLOSED" in second_user and "REPLACE_PLACE" in second_user
    assert closed not in second_user.split("쓸 수 있는 후보")[1]  # 떨어진 장소는 후보에서 빠진다
    assert closed not in {s.place_id for p in run.result.plans for s in p.stops}
    assert run.log.llm_calls == 2 and run.log.replan_notes == [note]


def test_three_rounds_without_enough_passes_gives_ok_false(request_normal, region_candidates):
    # 어떤 코스든 귀가 시간 실패(SHORTEN_STAY) → 매 라운드 다시 골라도 못 맞춘다
    t = tools_for(request_normal, region_candidates, fail_all=("RETURN", "SHORTEN_STAY"))
    counter = {"n": 0}

    def responder(system, user):
        if "아래 코스가 검증에서 떨어졌다" in user:
            counter["n"] += 1
            return replan_answer(
                disjoint_plans(region_candidates, REGION, COUNT, plans=1, start=counter["n"])[0], ["줄여 봄"]
            )
        return answer(disjoint_plans(region_candidates, REGION, COUNT))

    run = run_generation(request_normal, t, client=FakeLLMClient(responder=responder))
    r = run.result
    assert not r.ok and r.attempts == int(rules()["max_retries"])
    assert r.plans == [] and r.checks == []
    assert len(r.failures) == 3 and r.failures[0].failures[0].fix_hint == "SHORTEN_STAY"
    assert run.log.reason == NO_PASS and "0개" in run.log.reason_ko
    assert counter["n"] == 3 * (r.attempts - 1)  # 2라운드부터 떨어진 코스마다 1번씩 다시 고른다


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
    why = ["겹쳐서 교체"]
    client = FakeLLMClient(responses=[first, replan_answer(others[0], why), replan_answer(others[1], why)])
    run = run_generation(request_normal, tools_for(request_normal, region_candidates), client=client)
    assert run.result.ok and run.result.attempts == 2
    assert [c["user"].count("아래 코스가 검증에서 떨어졌다") for c in plan_calls(client)] == [0, 1, 1]
    plans = run.result.plans
    limit = rules()["max_overlap_ratio"]
    assert all(overlap_ratio(a, b) <= limit for i, a in enumerate(plans) for b in plans[i + 1 :])
    assert "너무 겹친다" in client.calls[1]["user"]


def test_llm_not_configured_stops_immediately(request_normal, region_candidates, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "some-real-model")  # LLM_API_KEY 없음 → config 오류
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
    """1라운드 검증 실패 이유는, 다시 고르기 답이 형식 오류뿐이어도 지워지지 않는다."""
    closed = {c.place_id for c in region_candidates[:4]}
    t = tools_for(request_monday, region_candidates, closed_on={"월": closed})
    first = answer(disjoint_plans(region_candidates, REGION, COUNT))
    client = FakeLLMClient(responses=[first] + ["JSON 아님"] * 6)  # 다시 고르기 답을 일부러 틀린 형식으로
    run = run_generation(request_monday, t, client=client)
    assert not run.result.ok and run.result.attempts == int(rules()["max_retries"])
    assert len(run.result.failures) == 1 and run.result.failures[0].failures[0].rule == "CLOSED"
    # 2라운드: 다시 고르기 요청이 형식 오류 → 그 자리는 3라운드에 compose_plans로 새로 받는다
    assert all("아래 코스가 검증에서 떨어졌다" in c["user"] for c in client.calls[1:4])
    assert all("아래 코스가 검증에서 떨어졌다" not in c["user"] for c in client.calls[4:])
    assert len(plan_calls(client)) == 7
    assert run.log.replan_notes == []  # 쓸 수 있는 답이 없었으니 고친 이유도 없다


def _always_failing(request, cands):
    """어떤 코스든 귀가 시간 실패 → 다시 고른 코스도 계속 떨어진다. (도구, 가짜 LLM 응답 함수)"""
    t = tools_for(request, cands, fail_all=("RETURN", "SHORTEN_STAY"))
    first = answer(disjoint_plans(cands, REGION, COUNT))
    redo = replan_answer(disjoint_plans(cands, REGION, COUNT, plans=1, start=12)[0], ["줄여 봄"])

    def respond(system, user):
        return redo if "아래 코스가 검증에서 떨어졌다" in user else first

    return t, respond


def test_deadline_stops_before_next_round_with_timeout_reason(request_monday, region_candidates):
    t, respond = _always_failing(request_monday, region_candidates)
    client = FakeLLMClient(responder=respond)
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
    t, respond = _always_failing(request_monday, region_candidates)

    def slow(system, user):
        clock["t"] += 10.0  # LLM 호출 1번에 10초. 1라운드=호출 1번(10초), 2라운드=다시 고르기 3번(30초)
        return respond(system, user)

    client = FakeLLMClient(responder=slow)
    run = run_generation(request_monday, t, client=client, deadline_sec=45)
    # 1라운드 후 남은 35초 > 10초 → 2라운드 진행(30초), 그 뒤 남은 5초 < 30초 → 중단
    assert run.result.attempts == 2 and run.log.reason == TIMEOUT
    assert len(plan_calls(client)) == 4  # 조합 1 + 떨어진 코스 3개 다시 고르기


def test_failures_when_last_round_ends_only_by_overlap(request_normal, region_candidates):
    """마지막 라운드가 겹침으로만 실패해도 이유가 로그에 남고, 다시 고른 이유는 기록되지 않는다."""
    first = disjoint_plans(region_candidates, REGION, COUNT, plans=1)[0]
    dup = dict(first, title="같은 구성")
    near = dict(first, title="또 같은 구성")
    same = replan_answer(first, ["겹침 해소 시도"])  # 다시 골라도 통과한 코스와 똑같이 낸다
    client = FakeLLMClient(responses=[answer([first, dup, near])] + [same] * 6)
    run = run_generation(request_normal, tools_for(request_normal, region_candidates), client=client)
    r = run.result
    assert not r.ok and r.attempts == int(rules()["max_retries"]) and len(r.plans) == 1
    assert r.failures == []  # 검증 실패는 없었다 (겹침뿐)
    assert run.log.reason == NO_PASS
    assert "마지막 라운드" in run.log.reason_ko and "너무 겹친다" in run.log.reason_ko
    assert run.log.replan_notes == []  # kept에 못 들어간 교체는 이유를 남기지 않는다
    assert any(e["note"] and "겹친다" in e["note"] for e in run.log.trace)


# ------------------------------------------------ 다시 고르기를 동시에 (eval이 서버와 같은 조건으로 잴 때)


def _replan_threads(monkeypatch, *, client, concurrent):
    import threading
    import time as _time

    from app.agent import pipeline
    from app.agent.replan import ReplanResult

    idents: list[int] = []

    def fake_replan(request, candidates, plan, check, passed, **kw):
        idents.append(threading.get_ident())
        _time.sleep(0.05)
        return ReplanResult(ok=True, plan=plan, changes=[plan.title], attempts=1)

    monkeypatch.setattr(pipeline, "replan_plan", fake_replan)
    stop = PlanStop(place_id="a", stay_min=30)
    plans = [PlanDraft(region="공주", title=f"p{i}", stops=[stop]) for i in range(3)]
    to_fix = [(p, None) for p in plans]
    out = pipeline._replan_all(
        None, [], to_fix, [], client=client, notes=None, prompt_version=None, concurrent=concurrent
    )
    return out, idents


def test_replan_all_with_client_is_sequential_by_default(monkeypatch):
    out, idents = _replan_threads(monkeypatch, client=object(), concurrent=False)
    assert len(set(idents)) == 1 and [r.plan.title for r in out] == ["p0", "p1", "p2"]


def test_replan_all_with_client_can_run_concurrently_and_keeps_order(monkeypatch):
    out, idents = _replan_threads(monkeypatch, client=object(), concurrent=True)
    assert len(set(idents)) == 3 and [r.plan.title for r in out] == ["p0", "p1", "p2"]


def test_replan_all_without_client_is_concurrent_as_before(monkeypatch):
    _, idents = _replan_threads(monkeypatch, client=None, concurrent=False)
    assert len(set(idents)) == 3


# ------------------------------------------------ 멈춘 LLM 호출


class _SometimesStuck:
    """stuck번째 호출들(1부터)은 답 없이 제한 시간을 다 쓰고, 나머지는 8초 만에 답한다."""

    def __init__(self, clock, respond, stuck):
        self.clock, self.respond, self.stuck = clock, respond, stuck
        self.calls = 0

    def complete(self, system, user, *, json_schema, timeout_sec, max_output_tokens):
        self.calls += 1
        if self.calls in self.stuck:
            self.clock["t"] += timeout_sec
            raise LLMTransportError("답이 오지 않았다")
        self.clock["t"] += 8
        return self.respond(system, user)


def _clock(monkeypatch):
    import app.agent.pipeline as pl

    clock = {"t": 0.0}
    monkeypatch.setattr(pl.time, "monotonic", lambda: clock["t"])
    return clock


def test_one_stuck_call_is_asked_again_in_time(request_normal, region_candidates, monkeypatch):
    clock = _clock(monkeypatch)
    good = answer(disjoint_plans(region_candidates, REGION, COUNT))
    client = _SometimesStuck(clock, lambda system, user: good, stuck={1})
    t = tools_for(request_normal, region_candidates)
    run = run_generation(request_normal, t, client=client, deadline_sec=60)
    assert run.result.ok and len(run.result.plans) == 3 and run.log.reason is None
    assert clock["t"] < 60


def test_passed_plans_survive_when_the_llm_goes_silent(request_monday, region_candidates, monkeypatch):
    """1라운드에 통과한 코스는, 다시 고르기 호출이 모두 멈춰도 마감 전에 돌려준다."""
    clock = _clock(monkeypatch)
    closed = {c.place_id for c in region_candidates[:4]}  # 첫 코스만 떨어진다
    t = tools_for(request_monday, region_candidates, closed_on={"월": closed})
    first = answer(disjoint_plans(region_candidates, REGION, COUNT))
    client = _SometimesStuck(clock, lambda system, user: first, stuck=set(range(2, 20)))
    run = run_generation(request_monday, t, client=client, deadline_sec=60)
    assert not run.result.ok and run.log.reason == LLM_UNAVAILABLE
    assert len(run.result.plans) == 2
    assert clock["t"] < 60
