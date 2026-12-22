"""교통편 시각표 (transit_routes.departures): 그날 실제로 떠나는 차를 고른다. 순수 함수.

시각표가 없는 노선은 빈 목록이다. 그때는 부르는 쪽이 첫차·막차만 보고 정한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from app.clock import KST
from app.repo.places import TransitRoute

WEEKDAYS = "월화수목금토일"


@dataclass(frozen=True)
class Run:
    """그날 떠나는 차 한 편."""

    depart: datetime
    arrive: datetime
    fare: int | None


def runs_on(route: TransitRoute, day: date, default_minutes: int | None = None) -> list[Run]:
    """그날 다니는 차 (떠나는 순서). 편에 시간·요금이 없으면 노선 값을 쓴다.
    걸리는 시간은 노선 값도 없으면 default_minutes다."""
    out = []
    for d in route.departures:
        if d.days and WEEKDAYS[day.weekday()] not in d.days:
            continue
        minutes = next((m for m in (d.minutes, route.minutes, default_minutes) if m is not None), 0)
        at = datetime.combine(day, d.at, tzinfo=KST)
        out.append(Run(at, at + timedelta(minutes=minutes), d.fare if d.fare is not None else route.fare))
    return sorted(out, key=lambda r: (r.depart, r.arrive))


def fare_at(route: TransitRoute, depart: datetime) -> int | None:
    """그 시각에 떠나는 차의 요금. 시각표에 없는 시각이면 노선 요금."""
    at = depart.astimezone(KST)
    return next((r.fare for r in runs_on(route, at.date()) if r.depart == at), route.fare)
