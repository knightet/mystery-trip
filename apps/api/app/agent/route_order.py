"""방문 순서 최적화 (코스 조합 뒤, 검증 때): LLM이 준 코스의 장소·머무는 시간은 두고 순서만 바꿔 본다.

- 장소가 5곳이면 순서는 120가지뿐이라 모두 validate_plan으로 검증한다 (하나에 0.3ms쯤).
  장소가 더 많으면 직선거리 합이 짧은 것부터 ORDER_TRIES개만 본다.
- 통과한 것(원래 순서 포함) 중 현지 이동(역·터미널 ↔ 장소, 장소 ↔ 장소)이 가장 짧은 것을 쓴다.
  이동은 짧아도 문 열기를 기다리느라 이동 + 기다림이 원래보다 길어지는 순서는 쓰지 않는다.
  지역 사이를 오가는 차는 순서와 상관없어 세지 않는다. 같으면 원래 순서를 쓴다.
  시간은 검증 결과에서 읽을 뿐 여기서 추정하지 않는다.
- 통과한 순서가 하나도 없으면 원래 순서와 원래 검증 결과를 그대로 돌려준다
  (다시 고르기가 원래 실패 이유를 쓴다).
- 지킬 조건: 야경 장소는 마지막, 원래 점심 시간대에 도착한 맛집·카페는 점심 시간대 유지,
  원래 같은 카테고리가 연달아 없었으면 없게, 이미 통과한 코스와 마지막 장소가 같아지지 않게
  (원래부터 같았으면 마지막 장소를 그대로 둔다).
- 좌표가 없거나 오류가 나거나 제한 시간이 지났으면 원래 순서로 간다. 시간·돈 계산은 하지 않는다.
"""

from __future__ import annotations

import logging
import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from itertools import permutations
from typing import Any

from agent_io import Candidate, PlanDraft, PlanStop, ValidationResult

from app.agent.planner import food_category
from app.clock import KST
from app.config import rules

log = logging.getLogger(__name__)

NIGHT_WORD = "야경"
ORDER_TRIES = 120  # 검증해 볼 순서 수 (규칙 값이 아니라 작업량 상한. 장소 5곳의 모든 순서)
MAX_STOPS = 8  # 이보다 장소가 많으면 순서를 바꾸지 않는다 (순열 수 제한)


@dataclass
class OrderChoice:
    plan: PlanDraft
    check: ValidationResult
    reorder: dict[str, Any] | None  # 순서를 바꿨을 때만: trace에 남길 바꾸기 전후 순서와 이동 시간(분)


def _km(a: Candidate, b: Candidate) -> float:
    assert a.lat is not None and a.lng is not None and b.lat is not None and b.lng is not None
    p1, p2 = math.radians(a.lat), math.radians(b.lat)
    dp, dl = p2 - p1, math.radians(b.lng - a.lng)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def _path_km(order: tuple[str, ...], by_id: dict[str, Candidate]) -> float:
    return sum(_km(by_id[a], by_id[b]) for a, b in zip(order, order[1:], strict=False))


def local_seconds(check: ValidationResult) -> tuple[int, int]:
    """현지에서 (이동하는 시간, 도착한 뒤 문 열기를 기다리는 시간) 합(초). 한쪽 끝이 장소인 MOVE만 센다."""
    stops = {t.place_id for t in check.timeline if t.kind == "STAY"}
    move, wait, arrived = 0.0, 0.0, None
    for t in check.timeline:
        if t.kind == "MOVE" and (t.from_id in stops or t.to_id in stops):
            move += (t.end_at - t.start_at).total_seconds()
            arrived = t.end_at
        elif t.kind == "STAY" and arrived is not None:
            wait += max(0.0, (t.start_at - arrived).total_seconds())
            arrived = None
    return int(move), int(wait)


def move_seconds(check: ValidationResult) -> int:
    return local_seconds(check)[0]


def _hm(check_time: Any) -> str:
    return check_time.astimezone(KST).strftime("%H:%M")


def _lunch_arrivals(check: ValidationResult, food_ids: set[str]) -> dict[str, bool]:
    """맛집·카페 장소별로 점심 시간대에 도착했는지 (도착 = 검증 timeline의 STAY 시작)."""
    r = rules()
    lo, hi = str(r["lunch_start"]), str(r["lunch_end"])
    return {
        t.place_id: lo <= _hm(t.start_at) <= hi
        for t in check.timeline
        if t.kind == "STAY" and t.place_id in food_ids
    }


def _has_adjacent_same(order: tuple[str, ...], by_id: dict[str, Candidate]) -> bool:
    pairs = zip(order, order[1:], strict=False)
    return any(set(by_id[a].categories) & set(by_id[b].categories) for a, b in pairs)


def _ids_text(order: tuple[str, ...] | list[str], by_id: dict[str, Candidate]) -> list[dict[str, str]]:
    return [{"place_id": p, "name": by_id[p].name} for p in order]


def _alternatives(
    plan: PlanDraft, by_id: dict[str, Candidate], kept_last_ids: frozenset[str]
) -> list[tuple[str, ...]]:
    """순서 조건(야경·연속 카테고리·마지막 장소)을 지키는 다른 순서. 직선거리가 짧은 것부터 ORDER_TRIES개.
    역·터미널까지의 길은 직선거리에 없으므로 원래보다 긴 순서도 뺀다고 정하지 않는다."""
    orig = tuple(s.place_id for s in plan.stops)
    night = {p for p in orig if NIGHT_WORD in by_id[p].name}
    orig_adjacent = _has_adjacent_same(orig, by_id)
    pin_last = orig[-1] in kept_last_ids  # 원래부터 이미 통과한 코스와 같음 → 마지막 장소는 그대로
    found: list[tuple[float, tuple[str, ...]]] = []
    for perm in permutations(orig):
        if perm == orig:
            continue
        if night and not all(p in night for p in perm[len(perm) - len(night) :]):
            continue
        if pin_last:
            if perm[-1] != orig[-1]:
                continue
        elif perm[-1] in kept_last_ids:
            continue
        if not orig_adjacent and _has_adjacent_same(perm, by_id):
            continue
        found.append((_path_km(perm, by_id), perm))
    found.sort()
    return [perm for _, perm in found[:ORDER_TRIES]]


def choose_order(
    plan: PlanDraft,
    check: ValidationResult,
    candidates: dict[str, Candidate],
    validate: Callable[[PlanDraft], ValidationResult],
    *,
    kept_last_ids: frozenset[str] = frozenset(),
    deadline: float | None = None,
) -> OrderChoice:
    """check는 plan(원래 순서)의 검증 결과. 오류가 나도 원래 순서를 돌려준다 (예외를 던지지 않는다)."""
    original = OrderChoice(plan, check, None)
    try:
        ids = [s.place_id for s in plan.stops]
        if len(ids) < 3 or len(ids) > MAX_STOPS or len(set(ids)) != len(ids):  # 2곳은 방향만 바뀐다
            return original
        if any(
            p not in candidates or candidates[p].lat is None or candidates[p].lng is None for p in ids
        ):
            return original
        by_id = {p: candidates[p] for p in ids}
        food = food_category()
        food_ids = {p for p in ids if food in by_id[p].categories}
        lunch_before = _lunch_arrivals(check, food_ids)
        keep_lunch = {p for p, ok in lunch_before.items() if ok}  # 원래 점심 시간대에 도착한 식당

        stay = {s.place_id: s.stay_min for s in plan.stops}
        best: tuple[tuple[int, int], tuple[str, ...], ValidationResult] | None = None
        orig = local_seconds(check)
        for perm in _alternatives(plan, by_id, kept_last_ids):
            if deadline is not None and time.monotonic() >= deadline:
                break
            cand_plan = plan.model_copy(
                update={"stops": [PlanStop(place_id=p, stay_min=stay[p]) for p in perm]}
            )
            try:
                res = validate(cand_plan)
            except Exception as e:  # 이 순서만 버린다
                log.warning("순서 검증 오류 (%s): %s", plan.title, e)
                continue
            if not res.passed:
                continue
            if keep_lunch:
                after = _lunch_arrivals(res, food_ids)
                if not all(after.get(p, False) for p in keep_lunch):
                    continue
            secs = local_seconds(res)
            if check.passed and sum(secs) > sum(orig):  # 덜 움직이는 대신 문 앞에서 더 오래 기다린다
                continue
            if best is None or secs < best[0]:
                best = (secs, perm, res)
        if best is None:
            return original
        secs, perm, res = best
        if check.passed and secs >= orig:  # 같거나 느리면 원래 순서
            return original
        new_plan = plan.model_copy(
            update={"stops": [PlanStop(place_id=p, stay_min=stay[p]) for p in perm]}
        )
        info = {
            "before": _ids_text(ids, by_id),
            "after": _ids_text(perm, by_id),
            "before_passed": check.passed,
            "before_move_min": round(orig[0] / 60) if check.passed else None,
            "after_move_min": round(secs[0] / 60),
        }
        return OrderChoice(new_plan, res, info)
    except Exception as e:  # 순서 바꾸기 때문에 코스 만들기가 죽으면 안 된다
        log.warning("순서 바꾸기 오류 (%s): %s", plan.title, e)
        return original

