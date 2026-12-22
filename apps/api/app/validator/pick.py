"""교통편 표에서 방향에 맞는 노선 하나 고르기."""

from __future__ import annotations

from datetime import time

from app.repo.places import TransitRoute

OUT, IN = "가는 편", "오는 편"


def pick_route(routes: list[TransitRoute], direction: str) -> TransitRoute | None:
    """방향이 같은 노선이 여럿이면 막차가 늦은 쪽(없으면 첫 행). 세종 BRT B1·B2처럼 여럿일 수 있다."""
    same = [r for r in routes if r.direction == direction]
    if not same:
        return None
    return max(same, key=lambda r: (r.last_departure_next_day, r.last_departure or time.min))
