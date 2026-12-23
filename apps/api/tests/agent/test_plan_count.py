"""plan_count(A, #86 뒤): 필요한 코스 수만 만들기. 가짜 LLM + 가짜 도구, 네트워크·DB 없음."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.agent.llm import FakeLLMClient
from app.agent.pipeline import NO_PASS, generate_courses, run_generation
from app.agent.prompt import PLAN_COUNT
from tests.agent.conftest import answer, disjoint_plans, plan_calls, replan_answer
from tests.agent.fake_tools import FakeTools

pytestmark = pytest.mark.usefixtures("no_quick_fix")

REGION = "공주"
COUNT = 4


def _tools(req, cands, **kw):
    return FakeTools(request=req, candidates=cands, **kw)


def _cards(n: int) -> str:
    items = [
        {"index": i, "title": f"하루 {i}", "summary": f"천천히 걷는 {i}번째 하루"} for i in range(n)
    ]
    return json.dumps({"cards": items}, ensure_ascii=False)


@pytest.mark.parametrize("n", [1, 2, 3])
def test_plan_count_makes_exactly_n_plans(request_normal, region_candidates, n):
    # LLM이 3개를 줘도(더 많이 줘도) 필요한 수만 쓴다. 프롬프트에는 n개를 달라고 적힌다
    client = FakeLLMClient(responses=[answer(disjoint_plans(region_candidates, REGION, COUNT)), _cards(n)])
    t = _tools(request_normal, region_candidates)
    run = run_generation(request_normal, t, client=client, plan_count=n)
    r = run.result
    assert r.ok and len(r.plans) == n and len(r.checks) == n and r.failures == []
    assert f"서로 다른 코스 {n}개" in client.calls[0]["system"]
    # 필요한 수가 차면 남는 안은 검증도 하지 않는다 (같은 안의 순서 바꾼 후보 검증은 안 수에 넣지 않는다)
    assert len({p.title for p in t.validated}) == n
    assert len(run.log.card_copy) == n and run.log.card_copy_source == "llm"
    assert f"코스 {n}개" in client.calls[1]["system"]  # 카드 글 프롬프트도 n개


def test_none_means_three_and_default_call_is_unchanged(request_normal, region_candidates):
    client = FakeLLMClient(responses=[answer(disjoint_plans(region_candidates, REGION, COUNT))])
    t = _tools(request_normal, region_candidates)
    run = run_generation(request_normal, t, client=client, plan_count=None)
    assert run.result.ok and len(run.result.plans) == PLAN_COUNT == 3
    assert "서로 다른 코스 3개" in client.calls[0]["system"]


@pytest.mark.parametrize("bad", [0, -1, PLAN_COUNT + 1, 99, True])
def test_out_of_range_plan_count_raises_before_any_call(request_normal, region_candidates, bad):
    client = FakeLLMClient()
    t = _tools(request_normal, region_candidates)
    with pytest.raises(ValueError):
        run_generation(request_normal, t, client=client, plan_count=bad)
    with pytest.raises(ValueError):
        generate_courses(request_normal, t, client=client, plan_count=bad)
    assert client.calls == [] and t.listed == 0


def test_generate_courses_passes_plan_count(request_normal, region_candidates):
    client = FakeLLMClient(responses=[answer(disjoint_plans(region_candidates, REGION, COUNT)), _cards(2)])
    t = _tools(request_normal, region_candidates)
    res = generate_courses(request_normal, t, client=client, plan_count=2)
    assert res.ok and len(res.plans) == 2


def test_one_plan_is_replanned_until_it_passes(request_monday, region_candidates):
    closed = region_candidates[0].place_id
    t = _tools(request_monday, region_candidates, closed_on={"월": {closed}})
    first = disjoint_plans(region_candidates, REGION, COUNT, plans=1)  # 0번 코스가 휴무 장소를 포함
    redo = disjoint_plans(region_candidates, REGION, COUNT, plans=1, start=11)[0]
    client = FakeLLMClient(
        responses=[answer(first), replan_answer(redo, ["월요일 휴관이라 교체"]), _cards(1)]
    )
    run = run_generation(request_monday, t, client=client, plan_count=1)
    assert run.result.ok and run.result.attempts == 2 and len(run.result.plans) == 1
    assert [s.place_id for s in run.result.plans[0].stops if s.place_id == closed] == []
    assert len(plan_calls(client)) == 2  # 처음 조합 1번 + 그 코스만 다시 고르기 1번
    # 새로 조합이 아니라 다시 고르기라서 "다시 고를 코스 1개"만 요청한다
    assert "아래 코스가 검증에서 떨어졌다" in client.calls[1]["user"]
    assert run.log.replan_notes == ["월요일 휴관이라 교체"]
    assert len(run.log.card_copy) == 1 and run.log.card_copy_source == "llm"


def test_later_round_asks_only_for_missing_count(request_normal, region_candidates):
    # 2개 필요: 1라운드에 1개만 돌아오면 2라운드는 부족한 1개만 새로 달라고 한다
    client = FakeLLMClient(
        responses=[
            answer(disjoint_plans(region_candidates, REGION, COUNT, plans=1)),
            answer(disjoint_plans(region_candidates, REGION, COUNT, plans=1, start=8)),
            _cards(2),
        ]
    )
    t = _tools(request_normal, region_candidates)
    run = run_generation(request_normal, t, client=client, plan_count=2)
    assert run.result.ok and len(run.result.plans) == 2 and run.result.attempts == 2
    assert "서로 다른 코스 2개" in client.calls[0]["system"]
    assert "서로 다른 코스 1개" in client.calls[1]["system"]


def test_failure_reason_counts_against_requested_number(request_normal, region_candidates):
    t = _tools(request_normal, region_candidates, fail_all=("RETURN", "SHORTEN_STAY"))

    def responder(system, user):
        if "아래 코스가 검증에서 떨어졌다" in user:
            return replan_answer(disjoint_plans(region_candidates, REGION, COUNT, plans=1)[0], [])
        return answer(disjoint_plans(region_candidates, REGION, COUNT, plans=1))

    run = run_generation(
        request_normal, t, client=FakeLLMClient(responder=responder), plan_count=1
    )
    assert not run.result.ok and run.result.plans == [] and run.log.reason == NO_PASS
    assert len(run.result.failures) == 1 and run.log.card_copy == []  # 못 채우면 카드 글도 없다


def test_prompt_has_no_fixed_three_wording():
    from app.agent.prompt import prompt_set
    from app.paths import PROMPTS_DIR

    for name in (prompt_set().planner_file, "card_text.v1.md", "card_text.v2.md"):
        text = (PROMPTS_DIR / name).read_text(encoding="utf-8")
        assert "세 코스" not in text and "3장" not in text, name


def test_concurrent_runs_do_not_mix_results(sample, request_normal):
    # 지역 3곳을 동시에 돌린다. 지역마다 필요한 수(1·2·3)도 다르다. 결과가 서로 섞이면 안 된다.
    jobs = [("공주", 1), ("청주", 2), ("부여", 3)]

    def work(job):
        region, n = job
        cands = [c for c in sample.candidates if c.region == region]
        base = answer(disjoint_plans(cands, region, COUNT))
        # 코스 제목이 지역·번호를 담아 섞이면 바로 드러난다
        data = json.loads(base)
        for i, p in enumerate(data["plans"]):
            p["title"] = f"{region}-{i}"
        client = FakeLLMClient(responses=[json.dumps(data, ensure_ascii=False)])  # 카드 답 없음 → 템플릿 글
        t = _tools(request_normal, cands)
        return job, run_generation(request_normal, t, client=client, plan_count=n), cands

    for _ in range(5):  # 여러 번 돌려 경쟁 상태를 노린다
        with ThreadPoolExecutor(max_workers=3) as pool:
            out = list(pool.map(work, jobs))
        for (region, n), run, cands in out:
            ids = {c.place_id for c in cands}
            assert run.result.ok and len(run.result.plans) == n
            assert run.log.conditions["region"] == region
            assert all(p.region == region for p in run.result.plans)
            assert {s.place_id for p in run.result.plans for s in p.stops} <= ids
            assert set(run.log.candidates) == ids
            assert len(run.log.card_copy) == n
