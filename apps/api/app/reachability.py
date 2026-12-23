"""도착 가능 판정: 출발 지역 → 코스 지역 → 돌아올 지역을 그날 다닐 수 있는지 코스를 만들기 전에 본다.

순서:
1. 필요한 차(가는 편·오는 편, 대전 밖끼리면 대전에서 갈아타는 차까지)가 표에 다 있나   없으면 NO
2. 출발 시각 뒤에 탈 차가 남았나                                                      없으면 NO
3. 귀가 시각 안에 닿는 차가 있나                                                      없으면 NO
4. 차비가 1인 예산 안인가                                                             넘으면 NO
5. 차 타는 시간이 일정에 비해 너무 길지 않나 (rules.json ride_share_max)                길면 NO
   ride_share_near도 넘으면 far: 가까운 지역만으로 모자를 못 채울 때만 쓴다
6. 현지에서 쓸 시간이 고른 강도의 장소 수에 맞나
   맞으면 EASY, 장소를 줄여야 맞거나 빠듯하면 HARD(쓸 강도를 함께 준다), 가장 가벼운 강도도 안 되면 NO
차를 타지 않는 코스(출발·코스·돌아올 지역이 모두 같음)는 늘 EASY다.

차를 탈 수 있는 시각은 검증 엔진 함수(earliest_departure·latest_arrival)로 구한다. 여기서는 되는 지역을
고를 뿐이고, 코스가 정말 되는지는 그대로 검증 엔진이 정한다.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Literal

from agent_io import GenerateRequest

from app import config
from app.candidates import usable
from app.clock import KST
from app.repo.places import TransitRoute
from app.timetable import Run, runs_on
from app.validator.engine import ValidationData, earliest_departure, latest_arrival

FEWER_STOPS = "FEWER_STOPS"  # 카드 risk_flags 값: 현지 시간이 짧아 고른 강도보다 장소를 줄인 코스

Grade = Literal["EASY", "HARD", "NO"]


@dataclass(frozen=True)
class Reach:
    region: str
    grade: Grade
    intensity: str  # 이 지역에서 쓸 강도 (EASY면 고른 그대로)
    reason_ko: str
    arrive_at: datetime | None = None  # 코스 지역에 닿는 시각
    leave_by: datetime | None = None  # 돌아올 차를 타러 터미널에 와야 하는 시각
    local_min: int | None = None  # 그 사이에 현지에서 쓸 수 있는 시간
    fare: int | None = None  # 지역 사이를 오가는 차비 합 (1인)
    fewer_stops: bool = False  # 고른 강도보다 장소를 줄였나
    ride_min: int = 0  # 지역 사이를 오가는 차를 타는 시간 합 (기다리는 시간은 빼고)
    far: bool = False  # 일정에 비해 먼 편이다. 가까운 지역이 모자랄 때만 쓴다
    tight: bool = False  # 어림으로는 현지 시간이 모자란다 (차와 차비는 된다). stretch 참고

    @property
    def ok(self) -> bool:
        return self.grade != "NO"

    @property
    def risk_flags(self) -> list[str]:
        return [FEWER_STOPS] if self.fewer_stops else []


def _at(day, t) -> datetime:
    return datetime.combine(day, t, tzinfo=KST)


def _first_ride(route: TransitRoute, start: datetime) -> tuple[datetime, int, int] | None:
    """(도착 시각, 요금, 타는 시간). 탈 차가 없으면 None. 시각표가 없으면 첫차·막차만 본다."""
    day = start.date()
    runs = runs_on(route, day)
    if runs:
        ride = next((r for r in runs if r.depart >= start), None)
        return (ride.arrive, ride.fare or 0, _minutes(ride)) if ride else None
    depart = max(start, _at(day, route.first_departure)) if route.first_departure else start
    if route.last_departure and not route.last_departure_next_day and depart > _at(day, route.last_departure):
        return None
    return depart + timedelta(minutes=route.minutes or 0), route.fare or 0, route.minutes or 0


def _last_ride(route: TransitRoute, end: datetime, ride_min: int,
               rules: dict) -> tuple[datetime, int, int] | None:
    """(터미널에 와야 하는 시각, 요금, 타는 시간). end까지 닿는 차가 없으면 None."""
    day = end.date()
    runs = runs_on(route, day, ride_min)
    leave, fare = end - timedelta(minutes=ride_min), route.fare or 0
    if runs:
        in_time = [r for r in runs if r.arrive <= end]
        if not in_time:
            return None
        leave = in_time[-1].depart - timedelta(minutes=rules["transfer_buffer_min"])
        fare, ride_min = in_time[-1].fare or 0, _minutes(in_time[-1])
    if route.last_departure:
        last = _at(day + timedelta(days=int(route.last_departure_next_day)), route.last_departure)
        leave = min(leave, last - timedelta(minutes=rules["return_buffer_min"]))
    return leave, fare, ride_min


def _minutes(run: Run) -> int:
    return int((run.arrive - run.depart).total_seconds() // 60)


def ride_limit(request: GenerateRequest, share: int) -> float:
    """이 일정에 차를 타도 되는 시간(분). 일정이 짧을수록 비율로도 더 줄어 가까운 지역만 남는다."""
    window = (request.return_by - request.depart_after).total_seconds() / 60
    return max(0.0, window - config.rules()["ride_keep_min"]) * share / 100


def levels(requested: str) -> list[dict]:
    """고른 강도부터 장소가 적은 쪽으로."""
    rows = config.load("intensity.json")["intensities"]
    top = next(r["place_count"] for r in rows if r["code"] == requested)
    return sorted((r for r in rows if r["place_count"] <= top), key=lambda r: -r["place_count"])


def judge(data: ValidationData, complete: bool = True) -> Reach:
    """data는 그 지역의 검증 자료(build_tools가 만든 것), complete는 plan_rides가 필요한 차를 다 찾았나."""
    request, region, rules = data.request, data.region, data.rules
    out, inb = data.outbound, data.inbound

    def no(reason: str, **known) -> Reach:
        return Reach(region, "NO", request.intensity, reason, **known)

    goes, returns = region != request.start_region, region != request.end_region
    if not goes and not returns:
        return Reach(region, "EASY", request.intensity, "출발 지역 안이라 지역 사이를 오가는 차가 필요 없다")
    if not complete or (goes and out is None) or (returns and inb is None):
        return no("바로 가거나 대전에서 갈아타고 다녀올 차가 없다")

    arrive, fare, ride = earliest_departure(data), 0, 0
    if goes:
        start = request.depart_after.astimezone(KST)
        if data.first is not None:  # 출발 지역 → 대전
            feeder = _first_ride(data.first, start)
            if feeder is None:
                return no(f"{start:%H:%M} 뒤에 {data.first.from_terminal}에서 떠나는 차가 없다")
            fare, ride = fare + feeder[1], ride + feeder[2]
        go = _first_ride(out, arrive)
        if go is None:
            return no(f"{arrive:%H:%M} 뒤에 {out.from_terminal}에서 떠나는 차가 없다")
        arrive, fare, ride = go[0], fare + go[1], ride + go[2]

    leave = latest_arrival(data)
    if returns:
        by = request.return_by.astimezone(KST)
        if data.last is not None:  # 대전 → 돌아올 지역
            onward = _last_ride(data.last, by, data.last.minutes or 0, rules)
            if onward is None:
                return no(f"{by:%H:%M}까지 {data.last.to_terminal}에 닿는 차가 없다", arrive_at=arrive)
            fare, ride = fare + onward[1], ride + onward[2]
        ride_min = next((r.minutes for r in (inb, out) if r is not None and r.minutes is not None), 0)
        back = _last_ride(inb, leave, ride_min, rules)
        if back is None:
            return no(f"{leave:%H:%M}까지 {inb.to_terminal}에 닿는 차가 없다", arrive_at=arrive)
        leave, fare, ride = back[0], fare + back[1], ride + back[2]

    # 가는 편에서 내린 뒤의 여유는 검증 엔진과 같게 뺀다
    local = int((leave - arrive).total_seconds() // 60) - (rules["transfer_buffer_min"] if goes else 0)
    known = {"arrive_at": arrive, "leave_by": leave, "local_min": local, "fare": fare, "ride_min": ride}
    if fare > request.budget_per_person:
        return no(f"차비 {fare:,}원이 1인 예산 {request.budget_per_person:,}원보다 많다", **known)
    if ride > ride_limit(request, rules["ride_share_max"]):
        return no(f"차만 {ride}분 타야 해서 일정에 비해 너무 멀다", **known)
    known["far"] = ride > ride_limit(request, rules["ride_share_near"])

    stays = [p.stay_min for p in data.places.values()
             if p.region == region and p.status == "검증완료" and usable(p)]
    stay = statistics.median(stays) if stays else 0

    def fits(n: int, move: int) -> bool:
        return local >= n * stay + (n + 1) * move

    rows = levels(request.intensity)
    if fits(rows[0]["place_count"], rules["reach_move_min"]):
        return Reach(region, "EASY", request.intensity, f"현지에서 {local}분 쓸 수 있다", **known)
    row = next((x for x in rows[1:] if fits(x["place_count"], rules["reach_move_min"])), rows[-1])
    if fits(row["place_count"], rules["reach_move_min_low"]):
        why = f"현지에서 {local}분뿐이라 {row['place_count']}곳만 간다"
        fewer = row["code"] != request.intensity
        return Reach(region, "HARD", row["code"], why, fewer_stops=fewer, **known)
    return no(f"현지에서 {max(local, 0)}분뿐이라 코스를 만들 수 없다", tight=local > 0, **known)


def stretch(reach: Reach, requested: str) -> Reach | None:
    """시간이 모자란다고 뺀 지역을 가장 가벼운 강도로 다시 볼 판정. 차가 없거나 차비가 넘는 지역이면 None.

    위 5번은 머무는 시간의 가운데값으로 어림한 것이라, 짧게 머무는 장소가 모인 지역은 실제로 되기도 한다.
    코스가 정말 되는지는 부르는 쪽이 규칙 조합기와 검증 엔진으로 확인해야 한다."""
    if reach.ok or not reach.tight:
        return None
    lightest = levels(requested)[-1]["code"]
    return replace(reach, grade="HARD", intensity=lightest, fewer_stops=lightest != requested)
