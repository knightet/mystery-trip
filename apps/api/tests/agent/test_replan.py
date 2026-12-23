"""다시 고르기(A4) 테스트. 가짜 LLM + 가짜 도구, 네트워크·DB 없음."""

import json
import threading
import time

import pytest
from agent_io import PlanDraft, PlanStop, ValidationFailure, ValidationResult

from app.agent.llm import FakeLLMClient, LLMTransportError
from app.agent.pipeline import render_trace, run_generation
from app.agent.prompt import load_templates, prompt_set, unresolved_names
from app.agent.replan import REPLAN_PROMPT_FILE, dropped_place_ids, replan_plan
from app.agent.route_order import OrderChoice
from app.config import rules
from tests.agent.conftest import answer, disjoint_plans, plan_calls, replan_answer
from tests.agent.fake_tools import FakeTools

REGION = "공주"
COUNT = 4
FAILED_MARK = "아래 코스가 검증에서 떨어졌다"


def _tools(req, cands, **kw):
    return FakeTools(request=req, candidates=cands, **kw)


def _ids(plan_json: dict) -> list[str]:
    return [s["place_id"] for s in plan_json["stops"]]


def test_failed_plan_only_is_replanned_and_passed_plans_stay(request_monday, region_candidates):
    closed = region_candidates[0].place_id
    t = _tools(request_monday, region_candidates, closed_on={"월": {closed}})
    first = disjoint_plans(region_candidates, REGION, COUNT)  # 0번 코스만 휴무 장소를 포함
    redo = disjoint_plans(region_candidates, REGION, COUNT, plans=1, start=11)[0]
    client = FakeLLMClient(responses=[answer(first), replan_answer(redo, ["월요일 휴관이라 교체"])])
    run = run_generation(request_monday, t, client=client)
    r = run.result
    assert r.ok and r.attempts == 2 and len(plan_calls(client)) == 2  # 다시 고르기는 안 하나만
    got = [[s.place_id for s in p.stops] for p in r.plans]
    assert got[:2] == [_ids(first[1]), _ids(first[2])]  # 통과한 코스는 그대로, 순서도 그대로
    assert got[2] == _ids(redo)
    # 요청에 실패 이유·통과한 코스가 들어가고, 떨어진 장소는 후보에서 빠진다
    user = client.calls[1]["user"]
    assert FAILED_MARK in user and '"rule":"CLOSED"' in user and '"fix_hint":"REPLACE_PLACE"' in user
    assert _ids(first[1])[0] in user.split("이미 통과한 코스")[1].split("쓸 수 있는 후보")[0]
    assert closed not in user.split("쓸 수 있는 후보")[1]
    assert "{{" not in user and "{{" not in client.calls[1]["system"]


def test_trace_and_notes_tell_draft_failure_and_replan(request_monday, region_candidates):
    closed = region_candidates[0].place_id
    t = _tools(request_monday, region_candidates, closed_on={"월": {closed}})
    first = disjoint_plans(region_candidates, REGION, COUNT)
    redo = disjoint_plans(region_candidates, REGION, COUNT, plans=1, start=11)[0]
    note = "월요일 휴관이라 교체"
    client = FakeLLMClient(responses=[answer(first), replan_answer(redo, [note, " "])])
    log = run_generation(request_monday, t, client=client).log
    assert log.replan_notes == [note] and log.replan_prompt_version == prompt_set().replan_version
    kinds = [(e["round"], e["kind"], e["passed"]) for e in log.trace]
    assert kinds == [(1, "compose", False), (1, "compose", True), (1, "compose", True), (2, "replan", True)]
    bad = log.trace[0]
    assert bad["failures"][0]["rule"] == "CLOSED" and bad["failures"][0]["place_id"] == closed
    assert log.trace[3]["replaced_from"] == bad["title"] and log.trace[3]["changes"] == [note]
    text = render_trace(log.trace)
    assert "AI 초안" in text and "다시 고른 코스" in text and "[CLOSED]" in text and note in text
    # 키·위치·개인 정보는 남기지 않는다
    blob = json.dumps(log.trace, ensure_ascii=False) + text
    for word in ("api_key", "LLM_API_KEY", "lat", "lng", "location", "@"):
        assert word not in blob


def test_reorder_hint_keeps_the_place_in_candidates(request_normal, region_candidates):
    late = region_candidates[1].place_id
    t = _tools(request_normal, region_candidates, fail_places={late: ("HOURS", "REORDER")})
    first = disjoint_plans(region_candidates, REGION, COUNT)
    ordered = json.loads(json.dumps(first[0]))
    ordered["stops"].sort(key=lambda s: s["place_id"] != late)  # 마감 장소를 앞으로
    # 다시 고른 안도 같은 장소 때문에 또 REORDER로 떨어지지만, 후보에는 남아 있어야 한다
    client = FakeLLMClient(responses=[answer(first), replan_answer(ordered, ["마감이 빨라 앞으로"])])
    run_generation(request_normal, t, client=client)
    user = client.calls[1]["user"]
    assert '"fix_hint":"REORDER"' in user
    assert late in user.split("쓸 수 있는 후보")[1]


def test_dropped_place_ids_only_for_replace_and_drop():
    def fail(rule, pid, hint):
        return ValidationFailure(rule=rule, place_id=pid, message_ko="x", fix_hint=hint)

    res = ValidationResult.model_construct(
        passed=False,
        failures=[
            fail("CLOSED", "a", "REPLACE_PLACE"),
            fail("BUDGET", "b", "DROP_PLACE"),
            fail("HOURS", "c", "REORDER"),
            fail("RETURN", None, "SHORTEN_STAY"),
        ],
    )
    assert dropped_place_ids(res) == {"a", "b"}


def test_unknown_place_id_in_replan_is_discarded_and_asked_again(request_monday, region_candidates):
    closed = region_candidates[0].place_id
    t = _tools(request_monday, region_candidates, closed_on={"월": {closed}})
    first = disjoint_plans(region_candidates, REGION, COUNT)
    bad = json.loads(json.dumps(first[0]))
    bad["stops"][1]["place_id"] = "지어낸-장소"
    redo = disjoint_plans(region_candidates, REGION, COUNT, plans=1, start=11)[0]
    client = FakeLLMClient(responses=[answer(first), replan_answer(bad), replan_answer(redo, ["교체"])])
    run = run_generation(request_monday, t, client=client)
    assert run.result.ok and run.result.attempts == 2 and run.log.llm_calls == 3
    assert "지어낸-장소" in client.calls[2]["user"]  # 이유를 붙여 다시 요청
    assert all(s.place_id != "지어낸-장소" for p in t.validated for s in p.stops)


def test_replan_prompt_has_no_hardcoded_numbers_and_fills_from_rules(request_normal, region_candidates):
    system, user = load_templates(REPLAN_PROMPT_FILE)
    assert "{{max_overlap_ratio}}" in user and "{{meal_count_min}}" in user and "{{place_count}}" in user
    failed = PlanDraft(
        region=REGION,
        title="실패",
        stops=[PlanStop(place_id=c.place_id, stay_min=60) for c in region_candidates[:COUNT]],
    )
    res = ValidationResult.model_construct(passed=False, failures=[])
    client = FakeLLMClient(responses=["JSON 아님"] * 3)
    out = replan_plan(request_normal, region_candidates, failed, res, [], client=client)
    assert not out.ok and out.error_kind == "json" and out.attempts == int(rules()["max_retries"])
    sent = client.calls[0]["user"]
    assert str(rules()["max_overlap_ratio"]) in sent
    assert unresolved_names(sent, client.calls[0]["system"]) == []


def test_overlap_after_replan_is_not_kept(request_normal, region_candidates):
    """다시 고른 안이 통과해도 통과한 코스와 너무 겹치면 쓰지 않고 다음 라운드에 또 고친다."""
    bad_place = region_candidates[0].place_id
    t = _tools(request_normal, region_candidates, fail_places={bad_place: ("RETURN", "REPLACE_PLACE")})
    first = disjoint_plans(region_candidates, REGION, COUNT)
    same_as_kept = first[1]  # 통과한 코스와 똑같이 낸다
    good = disjoint_plans(region_candidates, REGION, COUNT, plans=1, start=11)[0]
    client = FakeLLMClient(
        responses=[answer(first), replan_answer(same_as_kept), replan_answer(good, ["겹침 해소"])]
    )
    run = run_generation(request_normal, t, client=client)
    assert run.result.ok and run.result.attempts == 3
    assert "너무 겹친다" in client.calls[2]["user"]


@pytest.fixture
def no_reorder(monkeypatch):
    """검증 호출 수로 실패를 정하는 가짜 도구(_FirstThreeFail)를 위해 순서 바꾸기를 끈다.
    순서 후보 검증도 호출 수를 늘려, 떨어진 코스가 다시 고르기 전에 순서만 바꿔 통과하기 때문이다."""
    monkeypatch.setattr(
        "app.agent.pipeline.choose_order", lambda plan, check, *a, **k: OrderChoice(plan, check, None)
    )


class _FirstThreeFail(FakeTools):
    """1라운드 초안 3개만 떨어뜨리고, 다시 고른 안은 통과시킨다."""

    def validate_plan(self, plan):
        self.fail_all = ("RETURN", "SHORTEN_STAY") if len(self.validated) < 3 else None
        return super().validate_plan(plan)


def _server_client(monkeypatch, drafts, redo):
    """서버처럼 client 없이 부를 때 쓰일 가짜. 다시 고르기면 redo(몇 번째 초안인지)를 돌려준다."""

    def respond(system, user):
        if FAILED_MARK not in user:
            return answer(drafts)
        failed = user.split("떨어진 코스\n")[1].split("실패 이유")[0]
        return redo(next(i for i, d in enumerate(drafts) if _ids(d)[0] in failed))

    monkeypatch.setattr("app.agent.llm.get_client", lambda: FakeLLMClient(responder=respond))


def test_failed_plans_are_replanned_at_the_same_time_and_keep_order(
    request_normal, region_candidates, monkeypatch, no_reorder
):
    drafts = disjoint_plans(region_candidates, REGION, COUNT)
    together = threading.Barrier(3, timeout=5)  # 셋이 동시에 불려야 풀린다. 차례로 부르면 실패한다

    def redo(i):
        together.wait()
        time.sleep(0.05 * (2 - i))  # 답은 뒤 코스부터 온다
        return replan_answer(drafts[i], [f"{i}번 고침"])

    _server_client(monkeypatch, drafts, redo)
    tools = _FirstThreeFail(request_normal, region_candidates)
    run = run_generation(request_normal, tools, quick_repair=False)
    assert run.result.ok and run.result.attempts == 2 and run.log.llm_calls == 4
    assert [[s.place_id for s in p.stops] for p in run.result.plans] == [_ids(d) for d in drafts]
    assert run.log.replan_notes == ["0번 고침", "1번 고침", "2번 고침"]


def test_transport_failure_while_replanning_together_stops_the_run(
    request_normal, region_candidates, monkeypatch, no_reorder
):
    drafts = disjoint_plans(region_candidates, REGION, COUNT)

    def redo(i):
        if i == 1:
            raise LLMTransportError("연결 실패")
        return replan_answer(drafts[i])

    _server_client(monkeypatch, drafts, redo)
    tools = _FirstThreeFail(request_normal, region_candidates)
    run = run_generation(request_normal, tools, quick_repair=False)
    assert not run.result.ok and run.log.reason == "LLM_UNAVAILABLE"
