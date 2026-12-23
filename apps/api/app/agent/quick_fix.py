"""검증에서 떨어진 코스를 LLM에 다시 묻기 전에 장소 한 곳만 바꿔 살려 본다 (순서 바꾸기 다음).

- 같은 지역의 다른 후보로 한 곳만 바꾼 코스를 validate_plan으로 검사하고, 처음 통과한 것을 쓴다.
  나머지 장소·순서·머무는 시간은 AI가 고른 그대로다. 시간·돈·막차 계산은 validate_plan만 한다.
- 바꿔 보는 차례: 실패 이유에 나온 장소(같은 카테고리 → 다른 카테고리) → 그 밖의 장소(같은 → 다른).
  같은 차례 안에서는 앞뒤 장소에 직선거리로 가까운 후보부터다 (거리는 차례를 정하는 데만 쓴다).
- 그대로 지키는 것: 맛집·카페 수, 야경은 마지막(일몰 뒤 도착), 머무는 시간 범위, 원래 없던 같은 카테고리
  연달아 금지. 코스 겹침은 호출하는 쪽이 allowed로 알려 준다.
- 마지막 자리를 바꿀 때는 다른 코스의 마지막 장소(kept_last_ids)를 넣지 않는다.
- 살린 코스는 방문 순서를 다시 비교한다 (route_order). 바꾼 순서가 야경·마지막 장소 확인에서 떨어지면
  순서를 바꾸기 전의 통과한 코스를 쓴다.
- 검사 횟수·시간에 상한을 둔다. 못 살리거나 오류가 나면 None (지금처럼 LLM이 다시 고른다).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

from agent_io import Candidate, PlanDraft, PlanStop, ValidationResult

from app.agent.planner import food_category
from app.agent.route_order import NIGHT_WORD, _has_adjacent_same, _km, choose_order
from app.clock import KST
from app.config import load

log = logging.getLogger(__name__)

# 규칙 값이 아니라 작업량 상한 (코스 하나 기준)
MAX_CHECKS = 80
TIME_LIMIT_SEC = 1.0


@dataclass
class QuickFix:
    plan: PlanDraft
    check: ValidationResult
    info: dict[str, Any]  # trace에 남길 바꾼 장소와 이유
    reorder: dict[str, Any] | None = None  # 바꾼 뒤 방문 순서도 바꿨으면 route_order의 전후 기록


def _stay_for(cand: Candidate, old: int, low: int, high: int, keeps_short_stay: bool) -> int:
    """코스 고르기 프롬프트의 머무는 시간 규칙. AI가 그 자리에 준 값을 범위 안으로 맞춘다."""
    if keeps_short_stay and cand.stay_min < low:
        return cand.stay_min
    return min(max(old, low), high)


def _near(cand: Candidate, neighbors: list[Candidate]) -> float:
    if cand.lat is None or cand.lng is None:
        return float("inf")
    return sum(_km(cand, n) for n in neighbors if n.lat is not None and n.lng is not None)


def _swaps(
    ids: list[str], failed: list[str], by_id: dict[str, Candidate]
) -> Iterator[tuple[int, Candidate]]:
    """(바꿀 자리, 넣을 후보)를 시도할 차례대로."""
    food = food_category()
    spare = [c for c in by_id.values() if c.place_id not in ids]
    first = [ids.index(p) for p in failed if p in ids]
    rest = [i for i in range(len(ids)) if i not in first]
    for positions in (first, rest):
        for same in (True, False):
            queues = []
            for i in positions:
                old = by_id[ids[i]]
                around = [by_id[ids[j]] for j in (i - 1, i + 1) if 0 <= j < len(ids)]
                pool = [
                    c
                    for c in spare
                    if (c.categories[0] == old.categories[0]) is same
                    and (food in c.categories) is (food in old.categories)  # 맛집·카페 수는 그대로
                ]
                pool.sort(key=lambda c: (_near(c, around), c.place_id))
                queues.append([(i, c) for c in pool])
            # 한 자리에 횟수를 다 쓰지 않게 자리를 돌아가며 하나씩
            for k in range(max((len(q) for q in queues), default=0)):
                for q in queues:
                    if k < len(q):
                        yield q[k]


def _night_ok(ids: list[str], by_id: dict[str, Candidate], check: ValidationResult, sunset: str) -> bool:
    """야경 장소는 코스 끝에만 있고, 검증 결과의 도착 시각이 일몰 뒤여야 한다."""
    night = {p for p in ids if NIGHT_WORD in by_id[p].name}
    if not night:
        return True
    if not all(p in night for p in ids[-len(night) :]):
        return False
    return all(
        t.start_at.astimezone(KST).strftime("%H:%M") >= sunset
        for t in check.timeline
        if t.kind == "STAY" and t.place_id in night
    )


def quick_fix(
    plan: PlanDraft,
    check: ValidationResult,
    candidates: dict[str, Candidate],
    validate: Callable[[PlanDraft], ValidationResult],
    *,
    intensity: str,
    sunset: str,
    keeps_short_stay: bool,
    allowed: Callable[[PlanDraft], bool] = lambda _: True,
    kept_last_ids: frozenset[str] = frozenset(),
    deadline: float | None = None,
) -> QuickFix | None:
    """check에서 떨어진 plan을 한 곳만 바꿔 통과시킨다. 못 하면 None (예외를 던지지 않는다)."""
    try:
        ids = [s.place_id for s in plan.stops]
        if any(p not in candidates for p in ids):
            return None
        row = next(r for r in load("intensity.json")["intensities"] if r["code"] == intensity)
        low, high = row["stay_min_low"], row["stay_min_high"]
        failed = list(dict.fromkeys(f.place_id for f in check.failures if f.place_id))
        had_adjacent = _has_adjacent_same(tuple(ids), candidates)

        end = time.monotonic() + TIME_LIMIT_SEC
        if deadline is not None:
            end = min(end, deadline)
        checks, longest = 0, 0.0
        for i, cand in _swaps(ids, failed, candidates):
            if i == len(ids) - 1 and cand.place_id in kept_last_ids:
                continue
            new_ids = [*ids[:i], cand.place_id, *ids[i + 1 :]]
            if not had_adjacent and _has_adjacent_same(tuple(new_ids), candidates):
                continue
            stops = list(plan.stops)
            stay = _stay_for(cand, stops[i].stay_min, low, high, keeps_short_stay)
            stops[i] = PlanStop(place_id=cand.place_id, stay_min=stay)
            new_plan = plan.model_copy(update={"stops": stops})
            if not allowed(new_plan):
                continue
            # 지금까지 가장 느린 검사만큼도 안 남았으면 시작하지 않는다
            if checks >= MAX_CHECKS or time.monotonic() + longest >= end:
                break
            checks += 1
            started = time.monotonic()
            try:
                res = validate(new_plan)
            except Exception as e:  # 이 후보만 버린다
                log.warning("한 곳 바꾸기 검증 오류 (%s): %s", plan.title, e)
                continue
            finally:
                longest = max(longest, time.monotonic() - started)
            if not res.passed or not _night_ok(new_ids, candidates, res, sunset):
                continue
            old = candidates[ids[i]]
            final_plan, final_check, reorder = new_plan, res, None
            choice = choose_order(
                new_plan, res, candidates, validate, kept_last_ids=kept_last_ids, deadline=end
            )
            if choice.reorder:
                order = [s.place_id for s in choice.plan.stops]
                same_last = order[-1] in kept_last_ids and new_ids[-1] not in kept_last_ids
                night_ok = _night_ok(order, candidates, choice.check, sunset)
                if choice.check.passed and night_ok and not same_last:
                    final_plan, final_check, reorder = choice.plan, choice.check, choice.reorder
            return QuickFix(
                final_plan,
                final_check,
                {
                    "removed": {
                        "place_id": old.place_id, "name": old.name, "stay_min": plan.stops[i].stay_min,
                    },
                    "added": {"place_id": cand.place_id, "name": cand.name, "stay_min": stay},
                    "rules": list(dict.fromkeys(f.rule for f in check.failures)),
                    "reasons": list(dict.fromkeys(f.message_ko for f in check.failures)),
                    "checks": checks,
                },
                reorder,
            )
        return None
    except Exception as e:  # 한 곳 바꾸기 때문에 코스 만들기가 죽으면 안 된다
        log.warning("한 곳 바꾸기 오류 (%s): %s", plan.title, e)
        return None
