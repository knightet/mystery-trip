"""다시 뽑기: 앞에서 보여 준 코스를 기억해 다른 지역·다른 장소를 먼저 준다 (12/24, 이태희 요청).

앱은 다시 뽑을 때 바로 앞 결과의 generation_id를 redraw_of로 보낸다. 앞 결과의 요청에도 redraw_of가
남아 있어 같은 조건으로 뽑은 것들을 거슬러 올라가며 읽는다. 못 읽으면 처음 뽑는 것과 같다.
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, replace

from app.candidates import FOOD
from app.services.tools import CourseTools

log = logging.getLogger(__name__)

MAX_LOOK_BACK = 5  # 앱의 다시 뽑기는 3번이다. 기록을 끝없이 읽지 않게 두는 상한이라 규칙 값이 아니다


@dataclass(frozen=True)
class Shown:
    """앞에서 보여 준 코스. draws는 가까운 것부터, 한 번 뽑은 것마다 (지역, 장소 묶음)들."""

    draws: tuple[tuple[tuple[str, frozenset[str]], ...], ...] = ()

    def times(self, region: str) -> int:
        """이 지역을 보여 준 모자 수."""
        return Counter(r for draw in self.draws for r, _ in draw)[region]

    def _places(self, region: str, draws) -> frozenset[str]:
        return frozenset(p for draw in draws for r, ids in draw if r == region for p in ids)

    def skips(self, region: str, foods: set[str]) -> list[frozenset[str]]:
        """이 지역에서 빼 볼 장소들. 앞에서부터 해 보고, 코스가 안 되면 덜 빼는 다음 것으로 넘어간다."""
        every, last = self._places(region, self.draws), self._places(region, self.draws[:1])
        return list(dict.fromkeys([every, every - foods, last - foods, frozenset()]))


def read_shown(load: Callable[[str], dict | None], generation_id: str | None) -> Shown:
    draws, seen = [], set()
    try:
        while generation_id and generation_id not in seen and len(draws) < MAX_LOOK_BACK:
            seen.add(generation_id)
            row = load(generation_id)
            if row is None:
                break
            draws.append(tuple((p["region"], frozenset(s["place_id"] for s in p["stops"]))
                               for p in row.get("plans") or []))
            generation_id = (row.get("request") or {}).get("redraw_of")
    except Exception:  # 기록을 못 읽어도 코스는 만들어야 한다
        log.exception("앞에서 보여 준 코스를 읽지 못했습니다")
    return Shown(tuple(draws))


def without(tools: CourseTools, skip: frozenset[str]) -> CourseTools:
    """후보에서 skip 장소를 뺀 도구. 검증 자료는 그대로다."""
    if not skip:
        return tools
    left = [c for c in tools.candidates.candidates if c.place_id not in skip]
    return replace(tools, candidates=replace(tools.candidates, candidates=left))


def food_ids(tools: CourseTools) -> set[str]:
    return {c.place_id for c in tools.candidates.candidates if FOOD in c.categories}
