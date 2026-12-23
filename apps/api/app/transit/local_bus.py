"""버스가 드문 장소의 현지 이동: 어림값 대신 시·군이 공개한 버스 시각으로 계산한다 (12/23).

거리 추정은 버스가 자주 다닌다고 본다. 하루 몇 번뿐인 곳은 기다리는 시간이 길고 막차도 이르므로
data/local_bus.json(출처·확인 날짜 포함)의 시각에서 다음 차를 찾는다. 남은 차가 없으면 갈 수 없다.

- out: 시내(town)에서 떠나는 시각, back: 종점에서 시내로 떠나는 시각
- 장소마다 min: 시내에서 그 장소까지 타는 시간.
  walk_min: 정류장에서 걷는 시간(bus_walk_min보다 멀 때만)
- town_walk_min: 도착 터미널·역에서 시내 타는 곳까지 걷는 시간. 그만큼 일찍 떠나고 늦게 닿는 것으로 본다
- 쉬는 날이 있는 차는 파일에 넣지 않는다 (매일 다니는 차만).
  시간표가 바뀌는 날은 valid_from·valid_until로 나눈다
- 종점보다 앞에 있는 장소는 돌아오는 차가 (종점 min - 장소 min)만큼 늦게 지나간다
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

from app.clock import KST
from app.paths import REPO_ROOT
from app.transit.estimate import Point

LOCAL_BUS_JSON = REPO_ROOT / "data" / "local_bus.json"

Hop = Callable[[str, str], tuple[int, int]]  # 두 곳 사이 거리 추정 (분, 요금)


@dataclass(frozen=True)
class LocalBus:
    """시내와 외곽을 오가는 버스 한 갈래."""

    town: str  # 'terminal:이름' (data/terminals.csv)
    out: tuple[time, ...]
    back: tuple[time, ...]
    end_min: int  # 시내에서 종점까지 타는 시간
    ride: dict[str, int]  # place_id → 시내에서 타는 시간
    walk: dict[str, int]  # place_id → 정류장에서 걷는 시간
    fare: int
    valid_from: date = date.min
    valid_until: date = date.max


def _times(values: list[str], earlier: int = 0) -> tuple[time, ...]:
    out = []
    for v in values:
        h, m = v.split(":")
        start = int(h) * 60 + int(m) - earlier
        out.append(time(start // 60, start % 60))
    return tuple(sorted(out))


def load_local_buses(ids: dict[tuple[str, str], str], points: dict[str, Point], rules: dict,
                     path: Path = LOCAL_BUS_JSON) -> list[LocalBus]:
    """ids는 (지역, 장소 이름) → place_id. 장소 풀에 없는 이름은 건너뛴다. 파일이 없으면 빈 목록."""
    if not path.exists():
        return []
    est, buses = rules["estimate"], []
    for row in json.loads(path.read_text(encoding="utf-8")):
        name = f"{row['region']} {row['line']}"
        if not row.get("source_url") or not row.get("checked_at"):
            raise ValueError(f"출처나 확인 날짜가 없다: {name}")
        town = f"terminal:{row['town']}"
        if town not in points:
            raise ValueError(f"타는 곳 좌표가 없다: {name} {row['town']}")
        to_stop, ride, walk = row.get("town_walk_min", 0), {}, {}
        for stop in row["places"]:
            pid = ids.get((row["region"], stop["name"]))
            if pid is None or pid not in points:
                continue
            ride[pid] = to_stop + stop["min"]
            walk[pid] = max(est["bus_walk_min"], stop.get("walk_min", 0))
        if ride:
            buses.append(LocalBus(
                town=town,
                out=_times(row["out"], to_stop),
                back=_times(row["back"]),
                end_min=max(to_stop + row["end_min"], *ride.values()),
                ride=ride,
                walk=walk,
                fare=row.get("fare", est["city_bus_fare"]),
                valid_from=date.fromisoformat(row.get("valid_from", date.min.isoformat())),
                valid_until=date.fromisoformat(row.get("valid_until", date.max.isoformat())),
            ))
    return buses


def _next(times: tuple[time, ...], ready: datetime, offset: int = 0) -> datetime | None:
    """ready 뒤에 처음 지나는 차. offset은 떠난 곳에서 여기까지 온 시간(분)."""
    for at in times:
        here = datetime.combine(ready.date(), at, tzinfo=KST) + timedelta(minutes=offset)
        if here >= ready:
            return here
    return None


def _to_place(bus: LocalBus, pid: str, at: datetime) -> datetime | None:
    depart = _next(bus.out, at)
    return depart and depart + timedelta(minutes=bus.ride[pid] + bus.walk[pid])


def _to_town(bus: LocalBus, pid: str, at: datetime) -> datetime | None:
    depart = _next(bus.back, at + timedelta(minutes=bus.walk[pid]), bus.end_min - bus.ride[pid])
    return depart and depart + timedelta(minutes=bus.ride[pid])


def _between(bus: LocalBus, a: str, b: str, at: datetime) -> datetime | None:
    """같은 버스가 지나는 두 장소 사이."""
    ready = at + timedelta(minutes=max(bus.walk[a], bus.walk[b]))
    ra, rb = bus.ride[a], bus.ride[b]
    if rb >= ra:
        depart = _next(bus.out, ready, ra)
    else:
        depart = _next(bus.back, ready, bus.end_min - ra)
    return depart and depart + timedelta(minutes=abs(rb - ra))


def arrival(
    buses: list[LocalBus], from_id: str, to_id: str, depart_at: datetime, hop: Hop
) -> tuple[datetime, int] | None:
    """(가장 빨리 닿는 시각, 버스 요금). 그날 남은 차가 없으면 None.

    from_id나 to_id 가운데 하나는 buses에 있어야 한다.
    다른 쪽이 시내의 다른 곳이면 시내까지 거리로 추정한다."""
    at = depart_at.astimezone(KST)
    buses = [b for b in buses if b.valid_from <= at.date() <= b.valid_until]
    options: list[tuple[datetime, int]] = []

    def through_town(a: str, b: str) -> tuple[timedelta, int]:
        minutes, fare = (0, 0) if a == b else hop(a, b)
        return timedelta(minutes=minutes), fare

    leaving = [b for b in buses if from_id in b.ride]
    going = [b for b in buses if to_id in b.ride]
    for bus in leaving:
        end = _between(bus, from_id, to_id, at) if to_id in bus.ride else None
        if end:
            options.append((end, bus.fare))
        town = _to_town(bus, from_id, at)
        if town is None:
            continue
        if not going:
            took, fare = through_town(bus.town, to_id)
            options.append((town + took, bus.fare + fare))
        for onward in going:  # 시내로 나와 다른 버스로
            took, fare = through_town(bus.town, onward.town)
            end = _to_place(onward, to_id, town + took)
            if end:
                options.append((end, bus.fare + fare + onward.fare))
    if not leaving:
        for bus in going:
            took, fare = through_town(from_id, bus.town)
            end = _to_place(bus, to_id, at + took)
            if end:
                options.append((end, fare + bus.fare))
    return min(options, default=None)
