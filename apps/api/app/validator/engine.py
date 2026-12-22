"""검증 엔진 (B5): validate(plan, data) -> agent_io.ValidationResult.

순수 함수다. LLM·DB·네트워크를 부르지 않는다.
장소·공휴일·교통·이동 시간 함수는 ValidationData로 바깥에서 넣어 준다.
규칙 6개 (course-validator 스킬, 기획서 4-2):
CLOSED 휴무 · HOURS 운영시간 · RETURN 귀가 · BUDGET 예산 · TRAVEL 이동 · POOL 장소 풀.
숫자는 rules.json에서만 읽는다. 시각은 모두 KST aware datetime.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from agent_io import (
    GenerateRequest,
    PlanDraft,
    TimelineItem,
    TravelLeg,
    ValidationCost,
    ValidationFailure,
    ValidationResult,
)

from app.clock import KST
from app.opening import HolidayCalendar, Window, day_status
from app.repo.places import Holiday, Place, TransitRoute
from app.timetable import runs_on

TravelFn = Callable[[str, str, datetime], TravelLeg]

DAYTIME = "낮"  # places.time_slots 값 (노션 '시간대'). 이 값이 없는 곳은 해 진 뒤에만 간다 (야경 등)


def night_only(p: Place) -> bool:
    """시간대 값이 있는데 '낮'이 없다 = 해 질 녘·밤에만 가는 곳 (예 엑스포다리 야경).
    시간대 값이 없으면 제한 없음."""
    return bool(p.time_slots) and DAYTIME not in p.time_slots


def sunset_at(d: date, rules: dict) -> datetime:
    """그날 해 지는 시각: rules.json sunset_by_month(달별, 대전 월초 기준), 없으면 sunset_default."""
    hm = rules["sunset_by_month"].get(str(d.month), rules["sunset_default"])
    hour, minute = (int(x) for x in hm.split(":"))
    return datetime(d.year, d.month, d.day, hour, minute, tzinfo=KST)


class TravelUnavailable(Exception):
    """이동 시간을 구할 수 없다 (좌표 없음 등). get_travel이 던지면 TRAVEL 실패로 바꾼다."""


@dataclass
class ValidationData:
    """검증에 필요한 바깥 데이터. 서버(B7 build_tools)가 DB에서 채워 넣는다."""

    request: GenerateRequest
    region: str
    places: dict[str, Place]  # place_id → Place (운영시간·휴무 포함)
    holidays: list[Holiday]
    travel: TravelFn  # B6 get_travel
    rules: dict
    outbound: TransitRoute | None = None  # 대전 → 지역 (대전 지역은 없음)
    inbound: TransitRoute | None = None  # 지역 → 대전
    candidate_ids: set[str] | None = None  # list_candidates 결과. None이면 검증완료·지역만 본다
    notes: list[str] = field(default_factory=list)


def terminal_key(name: str) -> str:
    return f"terminal:{name}"


def _at(d: date, t) -> datetime:
    return datetime.combine(d, t, tzinfo=KST)


def _hm(dt: datetime) -> str:
    return dt.astimezone(KST).strftime("%H:%M")


class _Run:
    def __init__(self, plan: PlanDraft, data: ValidationData):
        self.plan, self.data, self.rules = plan, data, data.rules
        self.req = data.request
        self.day = self.req.trip_date
        self.cal = HolidayCalendar(data.holidays)
        self.failures: list[ValidationFailure] = []
        self.timeline: list[TimelineItem] = []
        self.transit = 0
        self.admission = 0
        self.estimate = False

    def fail(self, rule, place_id, message, hint):
        self.failures.append(
            ValidationFailure(rule=rule, place_id=place_id, message_ko=message, fix_hint=hint)
        )

    def name(self, pid: str) -> str:
        p = self.data.places.get(pid)
        return p.name if p else pid

    # ------------------------------------------------------------ 6. 장소 풀
    def check_pool(self) -> list[str]:
        """POOL 규칙. 일정 계산에 쓸 수 있는 place_id만 돌려준다."""
        ok, seen = [], set()
        for stop in self.plan.stops:
            pid = stop.place_id
            p = self.data.places.get(pid)
            if p is None or (self.data.candidate_ids is not None and pid not in self.data.candidate_ids):
                self.fail(
                    "POOL",
                    pid,
                    f"{pid}은(는) 후보 목록에 없는 장소다, 후보 목록의 place_id로 바꾸기",
                    "REPLACE_PLACE",
                )
                continue
            if p.status != "검증완료":
                self.fail(
                    "POOL",
                    pid,
                    f"{p.name}은(는) 검증완료 장소가 아니다(상태 {p.status}), 다른 장소로 바꾸기",
                    "REPLACE_PLACE",
                )
                continue
            if p.region != self.data.region or self.plan.region != self.data.region:
                self.fail(
                    "POOL",
                    pid,
                    f"{p.name}은(는) {p.region} 장소라 {self.data.region} 코스에 넣을 수 없다, "
                    f"{self.data.region} 후보로 바꾸기",
                    "REPLACE_PLACE",
                )
                continue
            if pid in seen:
                self.fail(
                    "POOL",
                    pid,
                    f"{p.name}이(가) 코스에 두 번 들어 있다, 하나를 다른 장소로 바꾸기",
                    "REPLACE_PLACE",
                )
                continue
            seen.add(pid)
            ok.append(pid)
        return ok

    # ------------------------------------------------------------ 이동
    def move(self, from_id: str, to_id: str, at: datetime) -> datetime | None:
        try:
            leg = self.data.travel(from_id, to_id, at)
        except TravelUnavailable as e:
            self.fail(
                "TRAVEL",
                to_id if not to_id.startswith("terminal:") else from_id,
                f"{self.name(from_id)}에서 {self.name(to_id)}까지 이동 시간을 구할 수 없다({e}), "
                "다른 장소로 바꾸기",
                "REPLACE_PLACE",
            )
            return None
        self.timeline.append(
            TimelineItem(
                kind="MOVE",
                from_id=from_id,
                to_id=to_id,
                mode=leg.mode,
                start_at=leg.depart_at,
                end_at=leg.arrive_at,
                is_estimate=leg.is_estimate,
            )
        )
        self.transit += leg.fare
        self.estimate |= leg.is_estimate
        return leg.arrive_at

    # ------------------------------------------------------------ 1·2. 휴무·운영시간
    def visit(self, pid: str, stay_min: int, arrive: datetime) -> datetime | None:
        p = self.data.places[pid]
        st = day_status(p, self.day, self.cal, self.rules)
        if not st.is_open:
            if st.reason == "CLOSED":
                self.fail(
                    "CLOSED",
                    pid,
                    f"{p.name} {self.day:%m/%d}({'월화수목금토일'[self.day.weekday()]}) 휴무, "
                    "다른 장소로 바꾸기",
                    "REPLACE_PLACE",
                )
            else:
                self.fail(
                    "HOURS",
                    pid,
                    f"{p.name}의 {self.day:%m/%d} 운영시간을 확인하지 못했다, 다른 장소로 바꾸기",
                    "REPLACE_PLACE",
                )
            return None
        if night_only(p):
            sunset = sunset_at(self.day, self.rules)
            # 야경 장소를 낮에 넣음 (12/22 임소영 요청). 기다려 맞추지 않고 실패로 돌려준다
            if arrive < sunset:
                self.fail(
                    "HOURS",
                    pid,
                    f"{p.name}은 해 진 뒤에만 가는 곳인데 {_hm(arrive)} 도착이라 일몰 {_hm(sunset)} 전이다, "
                    "순서를 뒤로(저녁) 옮기기",
                    "REORDER",
                )
        if p.fee_adult is None:
            self.estimate = True  # 이용료 모름 (맛집·카페 등) → 0원으로 보고 추정 표시
        else:
            self.admission += p.fee_adult
        stay = timedelta(minutes=stay_min)
        if st.always_open:
            return self.stay(pid, arrive, arrive + stay)
        windows: tuple[Window, ...] = st.windows
        for w in windows:
            start = max(arrive, w.open_at)
            last = w.last_entry_at or w.close_at
            if start <= last and start + stay <= w.close_at:
                return self.stay(pid, start, start + stay)
        # 어느 구간에도 맞지 않음 → 이유 고르기
        final = windows[-1]
        last_entry = final.last_entry_at or final.close_at
        if arrive > last_entry:
            self.fail(
                "HOURS",
                pid,
                f"{p.name}에 {_hm(arrive)} 도착이라 입장 마감 {_hm(last_entry)}을 넘긴다, "
                "순서를 앞으로 당기기",
                "REORDER",
            )
        else:
            start = max(arrive, final.open_at)
            self.fail(
                "HOURS",
                pid,
                f"{p.name}에서 {stay_min}분 머물면 {_hm(start + stay)}로 닫는 시각 "
                f"{_hm(final.close_at)}을 넘긴다, 머무는 시간 줄이기",
                "SHORTEN_STAY",
            )
        return self.stay(pid, arrive, arrive + stay)  # 뒤 일정 계산은 이어 간다

    def stay(self, pid: str, start: datetime, end: datetime) -> datetime:
        self.timeline.append(
            TimelineItem(kind="STAY", place_id=pid, start_at=start, end_at=end, is_estimate=False)
        )
        return end

    # ------------------------------------------------------------ 전체
    def run(self) -> ValidationResult:
        rules, req = self.rules, self.req
        pids = self.check_pool()
        stays = {s.place_id: s.stay_min for s in self.plan.stops}
        now = req.depart_after.astimezone(KST)
        here: str | None = None

        out = self.data.outbound
        if out is not None:  # 대전 → 지역 시외 이동
            depart = now
            runs = runs_on(out, self.day)
            ride = next((r for r in runs if r.depart >= now), None)  # 시각표가 있으면 실제로 탈 수 있는 첫 차
            last = runs[-1].depart.time() if runs else out.last_departure
            next_day = out.last_departure_next_day and not runs
            if ride is not None:
                depart = ride.depart
            elif not runs and out.first_departure and depart < _at(self.day, out.first_departure):
                depart = _at(self.day, out.first_departure)
            if last and not next_day and depart > _at(self.day, last):
                self.fail(
                    "TRAVEL",
                    None,
                    f"출발 가능 시각 {_hm(now)}이 {out.from_terminal} 막차 "
                    f"{last:%H:%M}보다 늦다, 출발 시각을 앞당기기",
                    "START_EARLIER",
                )
            minutes = out.minutes or 0
            if out.minutes is None:
                self.estimate = True
            arrive = ride.arrive if ride is not None else depart + timedelta(minutes=minutes)
            self.timeline.append(
                TimelineItem(
                    kind="MOVE",
                    from_id=terminal_key(out.from_terminal),
                    to_id=terminal_key(out.to_terminal),
                    mode=out.mode,
                    start_at=depart,
                    end_at=arrive,
                    is_estimate=out.minutes is None,
                )
            )
            fare = ride.fare if ride is not None else out.fare
            self.transit += fare or 0
            self.estimate |= out.fare_is_estimate or fare is None
            now = arrive + timedelta(minutes=rules["transfer_buffer_min"])  # 환승 여유
            here = terminal_key(out.to_terminal)

        for pid in pids:
            if here is not None:
                got = self.move(here, pid, now)
                if got is None:
                    here = None
                    continue
                now = got
            now = self.visit(pid, stays[pid], now) or now
            here = pid

        return self.finish(now, here, pids)

    # ------------------------------------------------------------ 3. 귀가 · 4. 예산
    def finish(self, now: datetime, here: str | None, pids: list[str]) -> ValidationResult:
        rules, req = self.rules, self.req
        buffer = timedelta(minutes=rules["return_buffer_min"])
        inb = self.data.inbound
        return_by = req.return_by.astimezone(KST)
        to_term = timedelta(0)

        if inb is not None:
            ride = (
                inb.minutes
                if inb.minutes is not None
                else (self.data.outbound.minutes if self.data.outbound else None)
            )
            if inb.minutes is None:
                self.estimate = True
            ride_td = timedelta(minutes=ride or 0)
            deadline = return_by - ride_td  # 이때까지 터미널에서 타야 귀가 시각 안에 도착
            why = f"귀가 시각 {_hm(return_by)}에 맞추려면 {_hm(deadline)}까지 타야 하는데"
            # 시각표가 있으면 귀가 시각 안에 닿는 마지막 차의 transfer_buffer_min 전까지는 터미널에 와야 한다
            board = timedelta(minutes=rules["transfer_buffer_min"])
            runs = runs_on(inb, self.day, ride)
            in_time = [r for r in runs if r.arrive <= return_by]
            if in_time:
                deadline = in_time[-1].depart - board
                why = (f"귀가 시각 {_hm(return_by)} 안에 닿는 마지막 차 {_hm(in_time[-1].depart)}의 "
                       f"{rules['transfer_buffer_min']}분 전({_hm(deadline)})을")
            if inb.last_departure:
                last_bus = _at(
                    self.day + timedelta(days=1 if inb.last_departure_next_day else 0), inb.last_departure
                )
                if last_bus - buffer < deadline:
                    deadline = last_bus - buffer
                    gap = rules["return_buffer_min"]
                    why = f"막차 {inb.last_departure:%H:%M}의 {gap}분 전({_hm(deadline)})을"
            term = terminal_key(inb.from_terminal)
            at_terminal = now
            if here is not None:
                got = self.move(here, term, now)
                if got is not None:
                    to_term = got - now
                    at_terminal = got
            bus = next((r for r in in_time or runs if r.depart >= at_terminal + board), None)
            fare = bus.fare if bus is not None else inb.fare
            self.timeline.append(
                TimelineItem(
                    kind="MOVE",
                    from_id=term,
                    to_id=terminal_key(inb.to_terminal),
                    mode=inb.mode,
                    start_at=bus.depart if bus is not None else at_terminal,
                    end_at=bus.arrive if bus is not None else at_terminal + ride_td,
                    is_estimate=inb.minutes is None,
                )
            )
            self.transit += fare or 0
            self.estimate |= inb.fare_is_estimate or fare is None
            if at_terminal > deadline or (runs and not in_time):
                self.fail(
                    "RETURN",
                    None,
                    f"{inb.from_terminal}에 {_hm(at_terminal)} 도착이라 {why} 넘긴다, "
                    "장소 하나를 빼거나 머무는 시간 줄이기",
                    "DROP_PLACE",
                )
        else:
            deadline = return_by
            if self.data.outbound is not None:
                self.data.notes.append(f"{self.data.region} 오는 편 교통 정보가 없어 귀가 시각만 봤다")
            if now > deadline:
                self.fail(
                    "RETURN",
                    None,
                    f"마지막 장소를 {_hm(now)}에 떠나 귀가 시각 {_hm(return_by)}을 넘긴다, "
                    "장소 하나를 빼거나 머무는 시간 줄이기",
                    "DROP_PLACE",
                )

        leave_by = deadline - to_term
        lead = timedelta(minutes=rules.get("return_alert_lead_min", rules["return_buffer_min"]))

        food = 0  # 안건 6 결정(12/21): 예산 = 대중교통 + 이용료. 식비 추정은 쓰지 않는다
        total = self.transit + self.admission + food
        if total > req.budget_per_person:
            pricey = max(pids, key=lambda i: self.data.places[i].fee_adult or 0, default=None)
            tip = (
                f", {self.data.places[pricey].name}처럼 이용료가 큰 장소를 빼거나 바꾸기"
                if pricey and (self.data.places[pricey].fee_adult or 0) > 0
                else ", 더 가까운 지역 코스로 바꾸기"
            )
            self.fail(
                "BUDGET",
                None,
                f"1인 비용 {total:,}원(교통 {self.transit:,} + 이용료 {self.admission:,})이 "
                f"예산 {req.budget_per_person:,}원보다 {total - req.budget_per_person:,}원 많다{tip}",
                "REPLACE_PLACE",
            )

        return ValidationResult(
            passed=not self.failures,
            failures=self.failures,
            timeline=self.timeline,
            cost=ValidationCost(
                transit=self.transit,
                admission=self.admission,
                food_estimate=food,
                total=total,
                is_estimate=self.estimate,
            ),
            leave_last_place_by=leave_by,
            return_alert_at=leave_by - lead,
        )


def validate(plan: PlanDraft, data: ValidationData) -> ValidationResult:
    """PlanDraft 하나를 규칙 6개로 검증한다. 실패 이유는 message_ko 한 문장으로 LLM에 그대로 넘길 수 있다."""
    return _Run(plan, data).run()
