"""코스 만드는 AI 호출 하나가 마감을 다 쓰지 못하게 하는 제한 (planner·replan·pipeline).

가짜 시계를 써서 실제로 기다리지 않는다.
"""

import time
from dataclasses import dataclass, field

import pytest

from app.agent import llm as llm_mod
from app.agent.llm import OUT_OF_TIME, FakeLLMClient, LLMTransportError, call_timeout
from app.agent.pipeline import LLM_UNAVAILABLE, run_generation
from app.agent.planner import compose_plans
from app.agent.replan import replan_plan
from app.config import rules
from tests.agent.conftest import answer, disjoint_plans
from tests.agent.fake_tools import FakeTools
from tests.agent.test_dev_run import _failed_with_timeline

REGION = "공주"
COUNT = 4


@pytest.fixture
def clock(monkeypatch):
    now = {"t": 1000.0}
    monkeypatch.setattr(time, "monotonic", lambda: now["t"])  # llm·planner·pipeline이 같은 time 모듈을 쓴다
    return now


@dataclass
class StallingClient:
    """호출마다 timeout_sec만큼 시계를 보내고 시간 초과로 실패한다.

    stall_first개 호출만 멈추고 그 뒤는 정상 답을 준다.
    """

    clock: dict
    ok_reply: str = ""
    stall_first: int = 10**9
    timeouts: list[float] = field(default_factory=list)

    def complete(self, system, user, *, json_schema, timeout_sec, max_output_tokens, image=None):
        self.timeouts.append(timeout_sec)
        if len(self.timeouts) <= self.stall_first:
            self.clock["t"] += timeout_sec
            raise LLMTransportError("시간 초과")
        return self.ok_reply


def margin() -> float:
    return float(rules()["copy_deadline_margin_sec"])


def per_request() -> int:
    return 1 + int(rules()["llm_transport_retries"])


def test_call_timeout_splits_remaining_time_and_has_no_new_rule_number(clock):
    assert call_timeout(None) is None
    deadline = clock["t"] + 60
    assert call_timeout(deadline) == pytest.approx((60 - margin()) / per_request())
    clock["t"] += 50
    assert call_timeout(deadline) == OUT_OF_TIME  # (10 - 5)/2 = 2.5초 < copy_min_call_sec
    assert llm_mod.OUT_OF_TIME < 0


def test_first_call_hangs_second_call_succeeds(request_normal, region_candidates, clock):
    good = answer(disjoint_plans(region_candidates, REGION, COUNT))
    client = StallingClient(clock, ok_reply=good, stall_first=1)
    deadline = clock["t"] + 60
    out = compose_plans(request_normal, region_candidates, client=client, deadline=deadline)
    assert out.ok and len(client.timeouts) == 2
    first_limit = (60 - margin()) / per_request()
    assert client.timeouts[0] == pytest.approx(first_limit)
    # 네트워크 재시도는 complete_json 안에서 같은 제한으로 한다
    assert client.timeouts[1] == pytest.approx(first_limit)
    assert clock["t"] < deadline  # 한 번 멈췄어도 마감 안


def test_both_calls_hang_and_it_ends_before_the_deadline(request_normal, region_candidates, clock):
    client = StallingClient(clock)
    deadline = clock["t"] + 60
    out = compose_plans(request_normal, region_candidates, client=client, deadline=deadline)
    assert not out.ok and out.error_kind == "transport"
    assert clock["t"] <= deadline - margin() + 1e-9  # 여유를 남기고 끝난다
    assert len(client.timeouts) == per_request()


def test_no_time_left_means_no_call(request_normal, region_candidates, clock):
    client = FakeLLMClient()
    out = compose_plans(request_normal, region_candidates, client=client, deadline=clock["t"] + 1)
    assert not out.ok and out.error_kind == "deadline" and out.attempts == 0 and client.calls == []


def test_without_deadline_everything_is_as_before(request_normal, region_candidates):
    good = answer(disjoint_plans(region_candidates, REGION, COUNT))
    client = FakeLLMClient(responses=[good])
    out = compose_plans(request_normal, region_candidates, client=client)
    assert out.ok
    # 호출 제한은 rules.json 값 그대로다
    assert client.calls[0]["timeout_sec"] == float(rules()["generate_timeout_sec"])


def test_replan_has_the_same_limit(request_monday, region_candidates, clock):
    failed, failure, _ = _failed_with_timeline(region_candidates)
    deadline = clock["t"] + 60
    client = StallingClient(clock)
    out = replan_plan(
        request_monday, region_candidates, failed, failure, [], client=client, deadline=deadline
    )
    assert not out.ok and out.error_kind == "transport" and clock["t"] <= deadline - margin() + 1e-9
    late = FakeLLMClient()
    out = replan_plan(
        request_monday, region_candidates, failed, failure, [], client=late, deadline=clock["t"] + 1
    )
    assert out.error_kind == "deadline" and late.calls == []


def test_pipeline_with_stalled_llm_returns_before_the_server_cuts(request_normal, region_candidates, clock):
    t = FakeTools(request=request_normal, candidates=region_candidates)
    client = StallingClient(clock)
    start = clock["t"]
    run = run_generation(request_normal, t, client=client, deadline_sec=60)
    assert clock["t"] - start <= 60 - margin() + 1e-9
    assert not run.result.ok and run.log.reason == LLM_UNAVAILABLE


def test_pipeline_normal_run_is_unchanged(request_normal, region_candidates):
    t = FakeTools(request=request_normal, candidates=region_candidates)
    client = FakeLLMClient(responses=[answer(disjoint_plans(region_candidates, REGION, COUNT))])
    run = run_generation(request_normal, t, client=client)
    assert run.result.ok and run.log.llm_calls == 1 and len(run.result.plans) == 3
    limit = (float(rules()["generate_timeout_sec"]) - margin()) / per_request()
    assert 0 < client.calls[0]["timeout_sec"] <= limit
