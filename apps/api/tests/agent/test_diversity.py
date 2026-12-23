"""A3: seed로 후보 섞기, 코스 분위기 차별화, few-shot 예시. 가짜 LLM, 네트워크·DB 없음."""

import json
import re

import pytest
from agent_io import PlanDraft

from app.agent.diversity import (
    BALANCED,
    category_groups,
    load_seed_examples,
    match_theme,
    pick_example,
    plan_themes,
    render_example,
    render_themes,
    resolve_seed,
    shuffle_candidates,
)
from app.agent.llm import FakeLLMClient
from app.agent.pipeline import run_generation
from app.agent.planner import food_category
from app.config import rules
from app.repo.examples import ExampleCourse
from tests.agent.conftest import answer, disjoint_plans, plan_calls, replan_answer
from tests.agent.fake_tools import FakeTools

pytestmark = pytest.mark.usefixtures("no_quick_fix")

COUNT = 4  # NORMAL 장소 수


def ids(cands):
    return [c.place_id for c in cands]


def prompt_order(user: str) -> list[str]:
    """프롬프트에 실린 후보 JSON에서 place_id를 나온 순서대로."""
    line = next(ln for ln in user.splitlines() if ln.startswith('[{"place_id"'))
    return [row["place_id"] for row in json.loads(line)]


def front_picker(system: str, user: str) -> str:
    """후보 앞쪽부터 3개 코스를 짜는 가짜 LLM (앞쪽만 고르는 모델의 최악 경우)."""
    order = prompt_order(user)
    region = re.search(r"- 지역: (\S+)", user).group(1)
    plans = [
        {
            "region": region,
            "title": f"앞쪽 {k}",
            "focus": [],
            "stops": [{"place_id": p, "stay_min": 60} for p in order[k * COUNT : (k + 1) * COUNT]],
        }
        for k in range(3)
    ]
    return answer(plans)


def run(request, cands, seed, **kw):
    client = FakeLLMClient(responder=front_picker)
    req = request.model_copy(update={"seed": seed})
    t = FakeTools(request=req, candidates=cands)
    return run_generation(req, t, client=client, **kw), client


# ---------- seed로 후보 순서 ----------


def test_same_seed_same_order_regardless_of_input_order(region_candidates):
    a = shuffle_candidates(region_candidates, 7)
    b = shuffle_candidates(list(reversed(region_candidates)), 7)
    assert ids(a) == ids(b)
    assert sorted(ids(a)) == sorted(ids(region_candidates))  # 장소는 그대로, 순서만


def test_different_seed_changes_order(region_candidates):
    assert ids(shuffle_candidates(region_candidates, 1)) != ids(shuffle_candidates(region_candidates, 2))


def test_resolve_seed_keeps_given_and_makes_one_when_missing():
    assert resolve_seed(0) == 0 and resolve_seed(42) == 42
    assert isinstance(resolve_seed(None), int)


def test_same_seed_twice_gives_same_prompt_order_and_log(request_normal, region_candidates):
    (r1, c1), (r2, c2) = run(request_normal, region_candidates, 5), run(request_normal, region_candidates, 5)
    assert prompt_order(c1.calls[0]["user"]) == prompt_order(c2.calls[0]["user"])
    assert r1.log.candidates == r2.log.candidates == prompt_order(c1.calls[0]["user"])
    assert r1.log.seed == r2.log.seed == 5
    assert "- seed: 5" in c1.calls[0]["user"]


def test_missing_seed_is_chosen_logged_and_reproducible(request_normal, region_candidates):
    req = request_normal.model_copy(update={"seed": None})
    tools = FakeTools(request=req, candidates=region_candidates)
    first = run_generation(req, tools, client=FakeLLMClient(responder=front_picker))
    chosen = first.log.seed
    assert isinstance(chosen, int)
    again, _ = run(request_normal, region_candidates, chosen)
    assert again.log.candidates == first.log.candidates


def test_different_seed_gives_different_plans(request_normal, region_candidates):
    (a, _), (b, _) = run(request_normal, region_candidates, 1), run(request_normal, region_candidates, 2)
    assert a.result.ok and b.result.ok
    sets_a = [frozenset(s.place_id for s in p.stops) for p in a.result.plans]
    sets_b = [frozenset(s.place_id for s in p.stops) for p in b.result.plans]
    assert set(sets_a) != set(sets_b)  # 장소 구성이 다른 코스가 1개 이상


# ---------- 코스 3개 분위기 ----------


def test_category_groups_come_from_config_in_pairs():
    groups = category_groups()
    assert groups[0] == ("역사·유산", "전시·예술")
    assert all(1 <= len(g) <= 2 for g in groups)
    assert all("쇼핑·거리" not in g for g in groups)  # enabled=false


def test_themes_are_three_and_deterministic(sample):
    cands = [c for c in sample.candidates if c.region == "대전"]
    a = plan_themes(cands, 3, 3, COUNT)
    assert len(a) == 3 and a == plan_themes(cands, 3, 3, COUNT)
    labels = [t.label for t in a]
    assert len(set(labels)) >= 2  # 서로 다른 분위기가 있다
    assert render_themes(a).startswith("- 1번 코스: ")


def test_themes_vary_with_seed(sample):
    cands = [c for c in sample.candidates if c.region == "대전"]
    seen = {tuple(t.label for t in plan_themes(cands, s, 3, COUNT)) for s in range(12)}
    assert len(seen) > 1


def test_group_without_enough_candidates_is_not_used(region_candidates):
    """공주 후보는 일부 묶음이 모자란다. 모자란 묶음은 고르지 않고 '고르게 섞기'로 채운다."""
    themes = plan_themes(region_candidates, 1, 3, COUNT)
    assert len(themes) == 3
    first = [c.categories[0] for c in region_candidates]
    for t in themes:
        if t.categories:
            assert sum(1 for f in first if f in t.categories) >= COUNT // 2
        else:
            assert t.label == BALANCED


def test_prompt_gets_themes_for_every_round(request_normal, region_candidates):
    run_, client = run(request_normal, region_candidates, 4)
    system = client.calls[0]["system"]
    assert "{{plan_themes}}" not in system
    assert "- 1번 코스: " in system and "- 3번 코스: " in system


def test_overlap_still_triggers_rerequest(request_normal, region_candidates):
    """3개가 절반 넘게 겹치면 이유를 붙여 다시 요청한다 (A2 검사 재사용)."""
    base = disjoint_plans(region_candidates, "공주", COUNT, plans=1)[0]
    twin = json.loads(json.dumps(base))
    twin["title"] = "같은 구성"
    others = disjoint_plans(region_candidates, "공주", COUNT, plans=2, start=4)
    client = FakeLLMClient(responses=[answer([base, twin, others[0]]), answer(others[1:] + [others[0]])])
    req = request_normal.model_copy(update={"seed": 9})
    r = run_generation(req, FakeTools(request=req, candidates=region_candidates), client=client)
    assert "너무 겹친다" in client.calls[1]["user"]
    limit = rules()["max_overlap_ratio"]
    plans = r.result.plans
    for i, a in enumerate(plans):
        for b in plans[i + 1 :]:
            inter = {s.place_id for s in a.stops} & {s.place_id for s in b.stops}
            assert len(inter) / COUNT <= limit


def test_retry_round_only_lists_themes_of_missing_plans(request_normal, region_candidates):
    """1라운드에 2개만 받음 → 2라운드(새 조합) 프롬프트에는 분위기 1줄만."""
    base = disjoint_plans(region_candidates, "공주", COUNT, plans=2)
    redo = disjoint_plans(region_candidates, "공주", COUNT, plans=1, start=8)
    client = FakeLLMClient(responses=[answer(base), answer(redo)])
    req = request_normal.model_copy(update={"seed": 9})
    r = run_generation(req, FakeTools(request=req, candidates=region_candidates), client=client)
    assert r.result.ok and r.result.attempts == 2
    second = client.calls[1]["system"]
    assert "- 1번 코스: " in second and "- 2번 코스: " not in second


# ---------- few-shot ----------


def daejeon(sample):
    return [c for c in sample.candidates if c.region == "대전"]


def test_seed_examples_map_names_to_current_place_ids(sample):
    cands = daejeon(sample)
    examples = load_seed_examples(cands)
    assert examples, "샘플 대전 후보로 만들 수 있는 예시가 있어야 한다"
    known = set(ids(cands))
    for e in examples:
        assert e.region == "대전" and all(s["place_id"] in known for s in e.stops)


def test_one_example_per_region_and_only_from_current_candidates(sample):
    cands = daejeon(sample)
    e = pick_example(load_seed_examples(cands), cands, 1)
    assert isinstance(e, ExampleCourse) and e.region == "대전"
    # 후보에서 예시 장소를 하나 빼면 그 예시는 못 쓴다
    gone = e.stops[0]["place_id"]
    rest = [c for c in cands if c.place_id != gone]
    e2 = pick_example(load_seed_examples(cands), rest, 1)
    assert e2 is None or e2.code != e.code
    # 다른 지역 후보에는 대전 예시를 쓰지 않는다
    gongju = [c for c in sample.candidates if c.region == "공주"]
    assert pick_example(load_seed_examples(cands), gongju, 1) is None


def test_holdout_codes_are_never_used(sample):
    cands = daejeon(sample)
    pool = load_seed_examples(cands)
    codes = frozenset(e.code for e in pool)
    assert pick_example(pool, cands, 1, exclude_codes=codes) is None
    keep = sorted(codes)[0]
    only = pick_example(pool, cands, 1, exclude_codes=codes - {keep})
    assert only is not None and only.code == keep


def test_example_text_has_no_title(sample):
    cands = daejeon(sample)
    e = pick_example(load_seed_examples(cands), cands, 1)
    text = render_example(e, cands)
    assert e.title not in text and e.stops[0]["place_id"] in text
    assert render_example(None, cands) is None


def test_prompt_contains_one_example_and_none_when_missing(request_normal, sample):
    cands = daejeon(sample)
    client = FakeLLMClient(responder=front_picker)
    req = request_normal.model_copy(update={"seed": 2})
    run_generation(req, FakeTools(request=req, candidates=cands), client=client)
    system = client.calls[0]["system"]
    assert "방문 순서:" in system and "(예시 없음)" not in system and system.count("방문 순서:") == 1

    client = FakeLLMClient(responder=front_picker)
    run_generation(req, FakeTools(request=req, candidates=cands), client=client, examples=[])
    assert "(예시 없음)" in client.calls[0]["system"]


# ---------- 분위기 배정: 코스의 실제 카테고리 구성으로 (LLM이 낸 순서와 무관) ----------

CATS = [n for g in category_groups() for n in g]
PER_CAT = 6


def synthetic(sample):
    """카테고리 6개 x 6곳짜리 대전 후보 (구성을 정확히 알 수 있게)."""
    base = sample.candidates[0]
    return [
        base.model_copy(update={"place_id": f"p-{ci}-{i}", "name": f"{cat}{i}", "region": "대전",
                                "categories": [cat]})
        for ci, cat in enumerate(CATS)
        for i in range(PER_CAT)
    ]


def stops_of(ci_idx: list[tuple[int, int]]):
    return [{"place_id": f"p-{ci}-{i}", "stay_min": 60} for ci, i in ci_idx]


def plan_for(theme, k: int, title: str, meal: bool = True) -> dict:
    """분위기에 맞는 코스. k가 다르면 장소가 안 겹친다.

    meal이면 맛집·카페가 없을 때 마지막 장소를 맛집·카페로 바꾼다 (식사 개수 검사).
    """
    if theme.categories:
        ids = [CATS.index(c) for c in theme.categories]
        picks = [(ci, 2 * k + j) for ci in ids for j in range(2)]
    else:  # 묶음 셋에 퍼뜨리기: 역사, 자연, 액티비티, 맛집 한 곳씩
        picks = [(ci, 4 + k) for ci in (0, 2, 4, 5)]
    food_idx = CATS.index(food_category())
    if meal and all(ci != food_idx for ci, _ in picks):
        picks[-1] = (food_idx, 5)
    return {"region": "대전", "title": title, "focus": [], "stops": stops_of(picks)}


def test_match_theme_uses_real_composition(sample):
    cands = synthetic(sample)
    themes = plan_themes(cands, 3, 3, COUNT)
    for i, t in enumerate(themes):
        d = plan_for(t, 0, "x")
        plan = PlanDraft(region=d["region"], title=d["title"], stops=d["stops"])
        assert match_theme(plan, cands, themes, {0, 1, 2}) == i


def test_themes_are_assigned_by_composition_when_llm_reverses_order(request_normal, sample):
    cands = synthetic(sample)
    seed = 3
    themes = plan_themes(cands, seed, 3, COUNT)
    assert sum(1 for t in themes if not t.categories) == 1
    reversed_plans = [plan_for(themes[i], 0, f"역순{i}") for i in (2, 1, 0)]  # 분위기 순서를 뒤집어 낸다
    failed = 2  # 맨 앞에 낸 코스(=분위기 3번)를 검증에서 떨어뜨린다. 순서로 짝지으면 엉뚱한 분위기가 남는다
    closed = {reversed_plans[0]["stops"][0]["place_id"]}
    redo = plan_for(themes[failed], 1, "다시")
    client = FakeLLMClient(responses=[answer(reversed_plans), replan_answer(redo, ["휴무라 교체"])])
    req = request_normal.model_copy(update={"seed": seed})
    weekday = "월화수목금토일"[req.trip_date.weekday()]
    t = FakeTools(request=req, candidates=cands, closed_on={weekday: closed})
    r = run_generation(req, t, client=client)
    # 떨어진 코스만 다시 고른다 (새 조합 호출 없이 다시 고르기 1번)
    assert r.result.ok and r.result.attempts == 2 and len(plan_calls(client)) == 2
    assert "아래 코스가 검증에서 떨어졌다" in client.calls[1]["user"]
