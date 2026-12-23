"""임시 조합기 — LLM 키·모델이 없을 때 쓴다 (generate.load_pipeline 안전장치, #38).

LLM 없이 후보에서 장소를 골라 PlanDraft 3개를 만들고 validate_plan으로 거른다.
진짜 파이프라인이 있으면 쓰이지 않는다.
12/21 에뮬레이터 실사용 점검 후 고친 점:
- 서로 가까운 장소끼리 묶는다 (기준 장소 하나 + 가까운 곳).
  예전에는 아무 곳이나 골라 택시가 필요한 외곽이 섞였다.
- 방문 순서는 이동 거리가 가장 짧은 순서로 (식사는 가운데쯤). 예전에는 여는 시각 순이라 지도에서 지그재그였다.
- 제목은 "부여 미스터리 코스 1" 대신 코스의 주된 장소 종류로 ("부여 역사·유산 산책"). 장소 이름은 넣지 않는다.
"""

from __future__ import annotations

import math
import random
from collections import Counter
from itertools import combinations, permutations

from agent_io import AgentTools, Candidate, GenerateRequest, PlanDraft, PlanResult, PlanStop

from app import config

FOOD = "맛집·카페"
# 임시 조합기는 LLM이 아니라서 카드마다 조합을 더 많이 시도한다 (검증은 코드라 싸다)
SEARCH_PER_CARD = 40
ORDERS_PER_PICK = 3  # 고른 장소 묶음마다 거리 짧은 순서 몇 개까지 검증해 볼지
TITLE_ENDINGS = ("산책", "탐방", "한 바퀴")
USED_PENALTY_KM = 3.0  # 이미 다른 카드에 쓴 장소는 이만큼 멀리 있는 것으로 본다 (카드끼리 겹침 줄이기)


# 넓게 찾기(wide_courses)의 작업량 상한. 규칙 값이 아니다
WIDE_CHECKS = 500  # 한 번에 검증해 볼 횟수
WIDE_POOL = {4: 16, 5: 12}  # 장소 수가 많으면 묶음이 너무 많아져, 시간이 덜 드는 곳만 이만큼 본다
WIDE_FOODS = 8
MIN_PER_KM = 4  # 이동 시간 어림(분). 검증해 볼 차례를 정할 때만 쓴다


def _level(intensity: str) -> dict:
    return next(i for i in config.load("intensity.json")["intensities"] if i["code"] == intensity)


def place_count(intensity: str) -> int:
    return _level(intensity)["place_count"]


def km(a: Candidate, b: Candidate) -> float:
    """두 장소 직선 거리(km). 좌표가 없으면 0 (검증완료 장소는 좌표가 있다)."""
    if None in (a.lat, a.lng, b.lat, b.lng):
        return 0.0
    p1, p2 = math.radians(a.lat), math.radians(b.lat)
    dp, dl = p2 - p1, math.radians(b.lng - a.lng)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def path_km(stops: list[Candidate]) -> float:
    return sum(km(x, y) for x, y in zip(stops, stops[1:], strict=False))


def pick_group(others: list[Candidate], foods: list[Candidate], n: int, rng: random.Random,
               used: dict[str, int]) -> list[Candidate]:
    """기준 장소 하나(덜 쓴 곳 중 무작위) + 그 근처 n-2곳 + 가장 가까운 식당 하나."""
    least = min((used.get(c.place_id, 0) for c in others), default=0)
    anchor = rng.choice([c for c in others if used.get(c.place_id, 0) == least])

    def cost(c: Candidate, center: Candidate) -> float:
        return km(center, c) + USED_PENALTY_KM * used.get(c.place_id, 0) + rng.random() * 0.5

    rest = [c for c in others if c.place_id != anchor.place_id]
    near = sorted(rest, key=lambda c: cost(c, anchor))[: n - 2]
    group = [anchor, *near]
    food = min(foods, key=lambda f: sum(km(f, c) for c in group) / len(group)
               + USED_PENALTY_KM * used.get(f.place_id, 0) + rng.random() * 0.5)
    return [*group, food]


def short_orders(group: list[Candidate], limit: int = ORDERS_PER_PICK) -> list[list[Candidate]]:
    """이동 거리가 짧은 방문 순서 limit개. 식당은 첫·끝이 아닌 가운데쯤에 둔다 (장소가 2곳이면 아무 데나)."""
    food = next(c for c in group if FOOD in c.categories)
    rest = [c for c in group if c is not food]
    n = len(group)
    slots = range(1, n - 1) if n >= 3 else range(n)
    seen, orders = set(), []
    for perm in permutations(rest):
        for i in slots:
            order = [*perm[:i], food, *perm[i:]]
            key = tuple(c.place_id for c in order)
            if key in seen or key[::-1] in seen:
                continue
            seen.add(key)
            orders.append(order)
    orders.sort(key=lambda o: (round(path_km(o), 3), [c.name for c in o]))
    return orders[:limit]


def title_for(region: str, k: int, stops: list[Candidate]) -> str:
    """주된 장소 종류로 만든 제목. 장소 이름은 넣지 않는다 (PARTIAL·RANDOM에서도 그대로 쓸 수 있게)."""
    cats = Counter(c.categories[0] for c in stops if FOOD not in c.categories)
    main = cats.most_common(1)[0][0] if cats else FOOD
    return f"{region} {main} {TITLE_ENDINGS[k % len(TITLE_ENDINGS)]}"


def _plan(region: str, k: int, order: list[Candidate]) -> PlanDraft:
    return PlanDraft(region=region, title=title_for(region, k, order),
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
        done = False
        for t in range(SEARCH_PER_CARD):
            attempts = min(tries, max(attempts, t + 1))  # 보고하는 시도 횟수는 max_retries까지만
            group = pick_group(others, foods, n, rng, used)
            key = frozenset(c.place_id for c in group)
            if key in seen:
                continue
            seen.add(key)
            for order in short_orders(group):
                plan = _plan(region, k, order)
                check = tools.validate_plan(plan)
                if check.passed:
                    plans.append(plan)
                    checks.append(check)
                    for pid in key:
                        used[pid] = used.get(pid, 0) + 1
                    done = True
                    break
                fails.append(check)
            if done:
                break
    ok = len(plans) == 3
    return PlanResult(ok=ok, plans=plans, checks=checks, failures=[] if ok else fails[-3:],
                      attempts=max(1, attempts))


def wide_courses(request: GenerateRequest, tools: AgentTools, need: int = 3) -> list[PlanDraft]:
    """시간이 빠듯할 때: 장소 묶음을 시간이 덜 들 것 같은 차례로 넓게 검증해 통과한 코스를 찾는다.

    stub_generate_courses는 무작위로 몇 묶음만 보고 머무는 시간을 줄이지 않아, 되는 코스가 있어도 놓친다
    (12/23: 대전 13:00~18:00에 되는 묶음이 675개 중 54개인데 오류가 났다). 머무는 시간은 그 강도 범위의
    가장 짧은 값까지만 줄인다. 서로 장소가 절반 넘게 겹치지 않는 코스 need개를 찾으면 멈추고, 모자라면
    겹치는 것을 뒤에 붙인다."""
    level = _level(request.intensity)
    n, low = level["place_count"], level["stay_min_low"]
    cands = [c for c in tools.list_candidates(request)
             if c.lat is not None and c.lng is not None and "야경" not in c.name]  # 야경은 해 진 뒤라야 한다
    foods = [c for c in cands if FOOD in c.categories]
    others = [c for c in cands if FOOD not in c.categories]
    if not foods or len(others) < n - 1:
        return []
    stay = {c.place_id: min(c.stay_min, low) for c in cands}
    far = {(a.place_id, b.place_id): km(a, b) for a in cands for b in cands}

    def lonely(c: Candidate) -> float:
        """이 장소를 넣으면 드는 시간 어림: 머무는 시간 + 가까운 다른 곳들까지의 이동."""
        near = sorted(far[c.place_id, o.place_id] for o in others if o is not c)[: n - 1]
        return stay[c.place_id] + MIN_PER_KM * sum(near) / max(1, len(near))

    if n in WIDE_POOL:
        others = sorted(others, key=lonely)[: WIDE_POOL[n]]
        foods = sorted(foods, key=lonely)[:WIDE_FOODS]

    def spread(ids: tuple[str, ...]) -> float:
        return sum(far[a, b] for a, b in combinations(ids, 2)) * 2 / len(ids)  # 돌아보는 거리 어림

    window = (request.return_by - request.depart_after).total_seconds() / 60
    def walk(ids: tuple[str, ...]) -> float:
        return sum(far[a, b] for a, b in zip(ids, ids[1:], strict=False))

    rng = random.Random(request.seed)  # 비슷한 묶음끼리는 seed마다 차례가 달라진다
    by_id = {c.place_id: c for c in cands}
    groups: list[tuple[float, tuple[str, ...]]] = []
    for food in foods:
        for rest in combinations(others, n - 1):
            ids = (food.place_id, *(c.place_id for c in rest))
            staying = sum(stay[i] for i in ids)
            if staying > window:
                continue
            cost = staying + MIN_PER_KM * spread(ids)
            groups.append((cost + rng.random() * 20, ids))
    groups.sort()

    def alike(a: frozenset[str], b: frozenset[str]) -> bool:
        return len(a & b) / n > config.rules()["max_overlap_ratio"]

    region = cands[0].region
    apart: list[tuple[frozenset[str], PlanDraft]] = []
    close: list[PlanDraft] = []
    checks = 0
    for _, ids in groups:
        if checks >= WIDE_CHECKS or len(apart) >= need:
            break
        key = frozenset(ids)
        twin = any(alike(key, k) for k, _ in apart)
        if twin and len(close) >= need:
            continue
        orders = sorted(permutations(ids), key=walk)
        for order in orders[:6]:
            if checks >= WIDE_CHECKS:
                break
            checks += 1
            stops = [by_id[i] for i in order]
            plan = PlanDraft(region=region, title=title_for(region, len(apart), stops),
                             stops=[PlanStop(place_id=i, stay_min=stay[i]) for i in order])
            if tools.validate_plan(plan).passed:
                if twin:
                    close.append(plan)
                else:
                    apart.append((key, plan))
                break
    return [p for _, p in apart] + close
