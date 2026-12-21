"""임시 조합기 — 소영 님 apps/api/app/agent/pipeline.generate_courses가 들어오기 전에만 쓴다.

LLM 없이 후보에서 장소를 골라 PlanDraft 3개를 만들고 validate_plan으로 거른다 (B7 프롬프트:
"아직 없으면 같은 모양의 가짜를 쓴다"). 조합 품질은 보지 않는다. 진짜 파이프라인이 있으면 쓰이지 않는다.
"""

from __future__ import annotations

import random
from datetime import datetime

from agent_io import AgentTools, Candidate, GenerateRequest, PlanDraft, PlanResult, PlanStop

from app import config

FOOD = "맛집·카페"
# 임시 조합기는 LLM이 아니라서 카드마다 무작위 조합을 더 많이 시도한다 (검증은 코드라 싸다)
SEARCH_PER_CARD = 40


def place_count(intensity: str) -> int:
    rows = config.load("intensity.json")["intensities"]
    return next(i["place_count"] for i in rows if i["code"] == intensity)


def _opens(c: Candidate, start: datetime) -> datetime:
    return min((w.open_at for w in c.open_windows), default=start) if not c.always_open else start


def _plan(region: str, k: int, food: Candidate, others: list[Candidate], start: datetime) -> PlanDraft:
    order = sorted(others, key=lambda c: (_opens(c, start), c.name))
    order.insert(min(len(order), (len(order) + 1) // 2), food)  # 식사는 가운데쯤
    return PlanDraft(region=region, title=f"{region} 미스터리 코스 {k + 1}",
                     stops=[PlanStop(place_id=c.place_id, stay_min=c.stay_min) for c in order])


def stub_generate_courses(request: GenerateRequest, tools: AgentTools) -> PlanResult:
    tries = config.rules()["max_retries"]
    cands = tools.list_candidates(request)
    n = place_count(request.intensity)
    foods = [c for c in cands if FOOD in c.categories]
    others = [c for c in cands if FOOD not in c.categories]
    rng = random.Random(request.seed)
    plans, checks, fails, seen = [], [], [], set()
    used: dict[str, int] = {}
    attempts = 0
    if not foods or len(others) < n - 1:
        return PlanResult(ok=False, plans=[], attempts=1)
    region = cands[0].region
    for k in range(3):
        for t in range(SEARCH_PER_CARD):
            attempts = min(tries, max(attempts, t + 1))  # 보고하는 시도 횟수는 max_retries까지만
            food = foods[(k + t + rng.randrange(len(foods))) % len(foods)]
            pick = sorted(others, key=lambda c: (used.get(c.place_id, 0), rng.random()))[: n - 1]
            plan = _plan(region, k, food, pick, request.depart_after)
            key = frozenset(s.place_id for s in plan.stops)
            if key in seen:
                continue
            check = tools.validate_plan(plan)
            if check.passed:
                plans.append(plan)
                checks.append(check)
                seen.add(key)
                for pid in key:
                    used[pid] = used.get(pid, 0) + 1
                break
            fails.append(check)
    ok = len(plans) == 3
    return PlanResult(ok=ok, plans=plans, checks=checks, failures=[] if ok else fails[-3:],
                      attempts=max(1, attempts))
