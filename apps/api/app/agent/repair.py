"""검증에서 떨어진 코스를 AI에 다시 묻지 않고 코드로 조금만 고쳐 본다 (12/23, 이태희 요청).

AI가 한 번 다시 고르는 데 몇 초씩 걸리는데, 떨어지는 까닭은 대개 시간이 조금 모자란 것이라 작게 고치면 된다.
1. 머무는 시간을 강도 범위의 가장 짧은 값으로 줄이고 순서를 바꿔 본다 (장소는 그대로).
2. 장소 하나만 다른 후보로 바꿔 본다. 검증이 바꾸라고 한 장소, 같은 분위기, 가까운 곳부터.
   그래도 안 되면 가장 나아진 것에서 하나 더 바꾼다 (AI가 고른 장소가 절반 이상 남을 때만).
둘 다 안 되면 None을 돌려주고, 부르는 쪽(pipeline)이 전처럼 AI에 다시 고르게 한다.

- 시간·돈은 계산하지 않는다. validate_plan이 통과라고 한 것만 쓴다.
- 코스 규칙은 지킨다: 식당은 식당끼리만 바꾸고(식사 수 유지), 실내·덜 알려진 곳·유명한 곳이 있었으면 남기고,
  야경 장소는 새로 넣지 않는다. 바꾼 뒤 장소 순서 조건은 route_order가 지킨다.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from agent_io import Candidate, PlanDraft, PlanStop, ValidationResult

from app.agent.planner import food_category
from app.agent.replan import dropped_place_ids
from app.agent.route_order import NIGHT_WORD, _has_adjacent_same, _path_km, choose_order
from app.config import load

log = logging.getLogger(__name__)

REPAIR_TRIES = 150  # 장소 하나를 바꾸려고 검증해 볼 횟수 (규칙 값이 아니라 작업량 상한. 하나에 0.3ms쯤)
ORDERS_PER_SWAP = 2  # 바꾼 장소를 넣어 볼 자리 수 (이동 거리가 짧은 것부터)


@dataclass
class Repair:
    plan: PlanDraft
    check: ValidationResult
    changes: list[str]  # 바꾼 이유 (trace·replan_notes에 남긴다)
    reorder: dict[str, Any] | None = None


def _stay_range(intensity: str) -> tuple[int, int]:
    row = next(r for r in load("intensity.json")["intensities"] if r["code"] == intensity)
    return int(row["stay_min_low"]), int(row["stay_min_high"])


def _with_stops(plan: PlanDraft, order: tuple[str, ...], stay: dict[str, int]) -> PlanDraft:
    return plan.model_copy(update={"stops": [PlanStop(place_id=p, stay_min=stay[p]) for p in order]})


def _keeps_rules(before: list[Candidate], after: list[Candidate]) -> bool:
    """원래 지키던 구성 규칙(실내 1곳, 유명한 곳 1곳, 덜 알려진 곳 1곳)이 바꾼 뒤에도 남아 있나."""
    kinds: tuple[Callable[[Candidate], bool], ...] = (
        lambda c: bool(c.indoor), lambda c: c.hidden_level == 1, lambda c: c.hidden_level >= 2,
    )
    return all(any(map(k, after)) or not any(map(k, before)) for k in kinds)


def repair_plan(
    plan: PlanDraft,
    check: ValidationResult,
    candidates: dict[str, Candidate],
    validate: Callable[[PlanDraft], ValidationResult],
    intensity: str,
    *,
    kept_last_ids: frozenset[str] = frozenset(),
    avoid_ids: frozenset[str] = frozenset(),
    deadline: float | None = None,
) -> Repair | None:
    """check는 떨어진 plan의 검증 결과. 못 고치거나 오류가 나면 None (예외를 던지지 않는다).

    kept_last_ids: 이미 통과한 코스들의 마지막 장소. avoid_ids: 다른 코스가 쓰는 장소 (새로 넣지 않는다)."""
    try:
        return _repair(plan, check, candidates, validate, intensity, kept_last_ids, avoid_ids, deadline)
    except Exception as e:  # 고치기 때문에 코스 만들기가 죽으면 안 된다
        log.warning("코스 고치기 오류 (%s): %s", plan.title, e)
        return None


def _repair(
    plan: PlanDraft, check: ValidationResult, candidates: dict[str, Candidate],
    validate: Callable[[PlanDraft], ValidationResult], intensity: str,
    kept_last_ids: frozenset[str], avoid_ids: frozenset[str], deadline: float | None,
) -> Repair | None:
    ids = tuple(s.place_id for s in plan.stops)
    if len(set(ids)) != len(ids) or any(p not in candidates for p in ids):
        return None
    low, high = _stay_range(intensity)
    stay = {s.place_id: s.stay_min for s in plan.stops}

    def done(fixed: PlanDraft, res: ValidationResult, *change: str) -> Repair:
        best = choose_order(fixed, res, candidates, validate, kept_last_ids=kept_last_ids, deadline=deadline)
        return Repair(best.plan, best.check, list(change), best.reorder)

    # 1) 머무는 시간만 줄이기. 원래 low보다 짧은 장소는 그대로 둔다
    short = {p: min(m, low) for p, m in stay.items()}
    late = any(f.rule in ("RETURN", "HOURS") for f in check.failures)
    if late and short != stay:
        fixed = _with_stops(plan, ids, short)
        got = done(fixed, validate(fixed), f"시간이 모자라 머무는 시간을 {low}분까지 줄임")
        if got.check.passed:
            return got
    if late:
        stay = short

    # 2) 장소 바꾸기. 한 곳으로 안 되면 가장 나아진 것에서 한 곳 더 (원래 장소가 절반 이상 남게)
    now, now_check, changes, fixed_in = _with_stops(plan, ids, stay), check, [], frozenset()
    for _ in range(max(1, len(ids) // 2)):
        found = _swap_one(now, now_check, candidates, validate, low if late else high, late,
                          fixed_in, kept_last_ids, avoid_ids, deadline)
        if found is None:
            return None
        now, now_check, old, new = found
        fixed_in |= {new}
        why = check.failures[0].message_ko if check.failures else "검증에서 떨어짐"
        changes.append(f"\"{candidates[old].name}\" 대신 \"{candidates[new].name}\" ({why})")
        if now_check.passed:
            return done(now, now_check, *changes)
    return None


def _badness(check: ValidationResult) -> tuple[int, float]:
    """덜 나쁜 안 고르기: 실패 수가 적은 것, 같으면 하루가 일찍 끝나는 것."""
    end = check.timeline[-1].end_at.timestamp() if check.timeline else float("inf")
    return len(check.failures), end


def _swap_one(
    plan: PlanDraft, check: ValidationResult, candidates: dict[str, Candidate],
    validate: Callable[[PlanDraft], ValidationResult], cap_min: int, late: bool,
    fixed_in: frozenset[str], kept_last_ids: frozenset[str], avoid_ids: frozenset[str],
    deadline: float | None,
) -> tuple[PlanDraft, ValidationResult, str, str] | None:
    """장소 하나를 바꾼 (안, 검증 결과, 뺀 장소, 넣은 장소). 통과한 것이 없으면 가장 나은 것.
    해 볼 것이 없으면 None. fixed_in은 앞에서 새로 넣은 장소라 다시 빼지 않는다."""
    ids = tuple(s.place_id for s in plan.stops)
    stay = {s.place_id: s.stay_min for s in plan.stops}
    food = food_category()
    before = [candidates[p] for p in ids]
    must = dropped_place_ids(check)
    adjacent = _has_adjacent_same(ids, candidates)
    swaps: list[tuple[tuple, str, str, list[tuple[str, ...]], int]] = []
    for old in ids:
        rest = tuple(p for p in ids if p != old)
        if old in fixed_in or any(candidates[p].lat is None or candidates[p].lng is None for p in rest):
            continue
        for new in candidates.values():
            if new.place_id in ids or new.place_id in avoid_ids or new.lat is None or new.lng is None:
                continue
            if (food in new.categories) != (food in candidates[old].categories) or NIGHT_WORD in new.name:
                continue
            if not _keeps_rules(before, [*(candidates[p] for p in rest), new]):
                continue
            orders = [(*rest[:i], new.place_id, *rest[i:]) for i in range(len(ids))]
            orders = [
                o for o in orders
                if o[-1] not in kept_last_ids
                and (adjacent or not _has_adjacent_same(o, candidates))
                and not any(NIGHT_WORD in candidates[p].name for p in o[:-1])
            ]
            if not orders:
                continue
            orders.sort(key=lambda o: _path_km(o, candidates))
            minutes = min(new.stay_min, cap_min)
            same = new.categories[:1] == candidates[old].categories[:1]
            # 이동 1km를 4분으로 본 어림은 해 볼 차례를 정할 때만 쓴다 (통과 여부는 검증 엔진)
            cost = _path_km(orders[0], candidates) * 4 + minutes - stay[old]
            swaps.append(((old not in must, not same, cost, old, new.place_id), old, new.place_id,
                          orders, minutes))
    swaps.sort(key=lambda s: s[0])
    # 같은 분위기만 보다가 끝나지 않게, 앞 차례와 '가장 가까워지는 것'을 번갈아 본다
    near = sorted(swaps, key=lambda s: s[0][2:])
    best: tuple[PlanDraft, ValidationResult, str, str] | None = None
    tries, seen = 0, set()
    for pair in zip(swaps, near, strict=True):
        for _, old, new_id, orders, minutes in pair:
            if (old, new_id) in seen:
                continue
            seen.add((old, new_id))
            for order in orders[:ORDERS_PER_SWAP]:
                if tries >= REPAIR_TRIES or (deadline is not None and time.monotonic() >= deadline):
                    return best
                tries += 1
                fixed = _with_stops(plan, order, {**stay, new_id: minutes})
                res = validate(fixed)
                if res.passed:
                    return fixed, res, old, new_id
                if best is None or _badness(res) < _badness(best[1]):
                    best = (fixed, res, old, new_id)
    return best
