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
from datetime import date, datetime, time, timedelta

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
from app.timetable import Run, runs_on
from app.validator.rides import END, START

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
    outbound: TransitRoute | None = None  # 코스 지역에 닿는 차 (출발 지역과 같으면 없음)
    inbound: TransitRoute | None = None  # 코스 지역을 떠나는 차 (돌아올 지역과 같으면 없음)
    candidate_ids: set[str] | None = None  # list_candidates 결과. None이면 검증완료·지역만 본다
    notes: list[str] = field(default_factory=list)
    first: TransitRoute | None = None  # 갈아탈 때만: 출발 지역 → 대전 (outbound 앞)
    last: TransitRoute | None = None  # 갈아탈 때만: 대전 → 돌아올 지역 (inbound 뒤)
    start_terminal: str | None = None  # 차를 안 타고 출발 위치도 안 골랐을 때 떠나는 출발 지역의 터미널·역
    end_terminal: str | None = None  # 돌아오는 차도 고른 도착 위치도 없을 때 돌아가는 터미널·역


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
        return p.name if p else pid.removeprefix("terminal:")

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
                next((i for i in (to_id, from_id) if not i.startswith(("terminal:", "point:"))), None),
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

    def follows_timetable(self, a: str, b: str) -> bool:
        """버스가 드물어 실제 버스 시각을 따르는 구간인지 (transit/local_bus.py)."""
        check = getattr(self.data.travel, "follows_timetable", None)
        return check is not None and check(a, b)

    def known_way(self, a: str, b: str, at: datetime, what: str) -> bool:
        """터미널·역 좌표가 없어 걸리는 시간을 모르면 False. 코스를 떨어뜨리지 않고 그 이동만 뺀다.
        남은 버스가 없는 것은 모르는 게 아니라 갈 수 없는 것이라 True (move가 TRAVEL 실패로 알린다)."""
        if self.follows_timetable(a, b):
            return True
        try:
            self.data.travel(a, b, at)
        except TravelUnavailable:
            self.data.notes.append(f"{what} 걸리는 시간을 몰라 뺐다")
            return False
        return True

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

    # ------------------------------------------------------------ 시외 이동
    def ride(self, route: TransitRoute, now: datetime) -> datetime:
        """now부터 탈 수 있는 첫 차를 탄다. 도착 시각을 돌려준다."""
        depart = now
        runs = runs_on(route, self.day)
        run = next((r for r in runs if r.depart >= now), None)  # 시각표가 있으면 실제로 탈 수 있는 첫 차
        last = runs[-1].depart.time() if runs else route.last_departure
        next_day = route.last_departure_next_day and not runs
        if run is not None:
            depart = run.depart
        elif not runs and route.first_departure and depart < _at(self.day, route.first_departure):
            depart = _at(self.day, route.first_departure)
        if last and not next_day and depart > _at(self.day, last):
            self.fail(
                "TRAVEL",
                None,
                f"출발 가능 시각 {_hm(now)}이 {route.from_terminal} 막차 "
                f"{last:%H:%M}보다 늦다, 출발 시각을 앞당기기",
                "START_EARLIER",
            )
        arrive = run.arrive if run is not None else depart + timedelta(minutes=route.minutes or 0)
        self.board(route, depart, arrive, run)
        return arrive

    def board(self, route: TransitRoute, depart: datetime, arrive: datetime, run: Run | None) -> None:
        """차 한 번을 일정과 비용에 넣는다."""
        guess = route.minutes is None
        self.timeline.append(
            TimelineItem(
                kind="MOVE",
                from_id=terminal_key(route.from_terminal),
                to_id=terminal_key(route.to_terminal),
                mode=route.mode,
                start_at=depart,
                end_at=arrive,
                is_estimate=guess,
            )
        )
        fare = run.fare if run is not None else route.fare
        self.transit += fare or 0
        self.estimate |= guess or route.fare_is_estimate or fare is None

    def change(self, a: TransitRoute, b: TransitRoute, now: datetime) -> datetime:
        """a에서 내려 b를 타러 간다. b를 탈 수 있는 시각을 돌려준다."""
        if a.to_terminal != b.from_terminal:
            now = self.move(terminal_key(a.to_terminal), terminal_key(b.from_terminal), now) or now
        return now + timedelta(minutes=self.rules["transfer_buffer_min"])

    # ------------------------------------------------------------ 전체
    def run(self) -> ValidationResult:
        rules, req = self.rules, self.req
        pids = self.check_pool()
        stays = {s.place_id: s.stay_min for s in self.plan.stops}
        now = req.depart_after.astimezone(KST)
        # 고른 출발 위치가 있으면 거기서 첫 차 타는 곳(또는 1번 장소)까지 가는 시간부터 센다
        here: str | None = START if req.start_point is not None else None

        out = self.data.outbound
        if out is not None:
            board = self.data.first or out
            if here is not None:
                now = self.move(here, terminal_key(board.from_terminal), now) or now
                now += timedelta(minutes=rules["departure_buffer_min"])
            if self.data.first is not None:  # 출발 지역 → 대전, 대전에서 갈아타기
                now = self.ride(self.data.first, now)
                now = self.change(self.data.first, out, now)
            now = self.ride(out, now) + timedelta(minutes=rules["transfer_buffer_min"])  # 환승 여유
            here = terminal_key(out.to_terminal)
        elif here is None and self.data.start_terminal and pids:
            base = terminal_key(self.data.start_terminal)
            if self.known_way(base, pids[0], now, f"{self.data.start_terminal}에서 첫 장소까지"):
                here = base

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

    def leave_by(self, here: str | None, home: str | None, deadline: datetime, took: timedelta) -> datetime:
        """마지막 장소를 늦어도 언제 떠나야 deadline까지 닿나.

        보통은 언제 떠나도 걸리는 시간이 같다. 버스 시각을 따르는 곳(transit/local_bus.py)은 떠나는 때마다
        기다리는 시간이 달라서, 닿을 수 있는 가장 늦은 때를 찾는다."""
        usual = deadline - took
        if here is None or home is None or not self.follows_timetable(here, home):
            return usual

        def arrives(at: datetime) -> datetime | None:
            try:
                return self.data.travel(here, home, at).arrive_at
            except TravelUnavailable:
                return None

        start = _at(self.day, time.min)
        at = deadline
        while at > start:
            end = arrives(at)
            if end is not None and end <= deadline:
                return at
            at -= timedelta(minutes=1)
        return usual

    # ------------------------------------------------------------ 3. 귀가 · 4. 예산
    def finish(self, now: datetime, here: str | None, pids: list[str]) -> ValidationResult:
        rules, req = self.rules, self.req
        buffer = timedelta(minutes=rules["return_buffer_min"])
        inb = self.data.inbound
        home: str | None = None  # 마지막 장소에서 가는 곳 (터미널·역 또는 고른 도착 위치)
        # 고른 도착 위치까지 가는 시간과 대전에서 갈아탈 시간을 뺀, 지역에서 타고 온 차가 닿아야 하는 시각
        return_by = latest_arrival(self.data)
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
            home = term = terminal_key(inb.from_terminal)
            at_terminal = now
            if here is not None:
                got = self.move(here, term, now)
                if got is not None:
                    to_term = got - now
                    at_terminal = got
            bus = next((r for r in in_time or runs if r.depart >= at_terminal + board), None)
            off = bus.arrive if bus is not None else at_terminal + ride_td
            self.board(inb, bus.depart if bus is not None else at_terminal, off, bus)
            final = inb
            if self.data.last is not None:  # 대전에서 갈아타고 돌아올 지역으로
                final = self.data.last
                off = self.ride(final, self.change(inb, final, off))
            if req.end_point is not None:
                self.move(terminal_key(final.to_terminal), END, off)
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
            if self.data.outbound is not None and req.end_region != self.data.region:
                self.data.notes.append(f"{self.data.region} 오는 편 교통 정보가 없어 귀가 시각만 봤다")
            if req.end_point is not None and here is not None:  # 마지막 장소 → 고른 도착 위치
                home = END
                got = self.move(here, END, now)
                if got is not None:
                    to_term, now = got - now, got
            elif here is not None and self.data.end_terminal:  # 지역만 골랐으면 그 지역의 터미널·역까지
                home = base = terminal_key(self.data.end_terminal)
                if self.known_way(here, base, now, f"마지막 장소에서 {self.data.end_terminal}까지"):
                    got = self.move(here, base, now) or now
                    to_term, now = got - now, got
            if now > deadline:
                self.fail(
                    "RETURN",
                    None,
                    f"마지막 장소를 {_hm(now - to_term)}에 떠나 귀가 시각 {_hm(return_by)}을 넘긴다, "
                    "장소 하나를 빼거나 머무는 시간 줄이기",
                    "DROP_PLACE",
                )

        leave_by = self.leave_by(here, home, deadline, to_term)
        lead = timedelta(minutes=rules.get("return_alert_lead_min", rules["return_buffer_min"]))

        food = 0  # 식비 추정은 쓰지 않는다 (안건 6)
        total = self.transit + self.admission + food
        if self.transit > req.budget_per_person:  # 예산은 교통비만 (12/23 결정). 이용료는 카드에 따로 보인다
            self.fail(
                "BUDGET",
                None,
                f"1인 교통비 {self.transit:,}원이 예산 {req.budget_per_person:,}원보다 "
                f"{self.transit - req.budget_per_person:,}원 많다, 걸어서 갈 수 있는 가까운 장소끼리 묶기",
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


def _minutes(data: ValidationData, a: str, b: str, at: datetime) -> timedelta:
    """a에서 b까지 걸리는 시간. 구할 수 없으면 0 (그 이동은 검증이 TRAVEL 실패로 알린다)."""
    if a == b:
        return timedelta(0)
    try:
        leg = data.travel(a, b, at)
    except TravelUnavailable:
        return timedelta(0)
    return leg.arrive_at - leg.depart_at


def _change_time(data: ValidationData, a: TransitRoute, b: TransitRoute, at: datetime) -> timedelta:
    walk = _minutes(data, terminal_key(a.to_terminal), terminal_key(b.from_terminal), at)
    return walk + timedelta(minutes=data.rules["transfer_buffer_min"])


def latest_arrival(data: ValidationData) -> datetime:
    """코스 지역에서 타고 온 차(inbound)가 늦어도 닿아야 하는 시각.

    대전에서 떠나 대전으로 돌아오고 도착 위치를 고르지 않았으면 귀가 시각 그대로다."""
    req, last = data.request, data.last
    by = req.return_by.astimezone(KST)
    final = last or data.inbound
    if final is not None and req.end_point is not None:
        by -= _minutes(data, terminal_key(final.to_terminal), END, by)
    if last is None or data.inbound is None:
        return by
    in_time = [r for r in runs_on(last, req.trip_date) if r.arrive <= by]
    leave = in_time[-1].depart if in_time else by - timedelta(minutes=last.minutes or 0)
    if last.last_departure and not in_time:
        day = req.trip_date + timedelta(days=1 if last.last_departure_next_day else 0)
        leave = min(leave, _at(day, last.last_departure))
    return leave - _change_time(data, data.inbound, last, leave)


def earliest_departure(data: ValidationData) -> datetime:
    """코스 지역으로 가는 차(outbound)를 가장 빨리 탈 수 있는 시각. 차를 안 타면 코스를 시작하는 시각."""
    req, first, out = data.request, data.first, data.outbound
    at = req.depart_after.astimezone(KST)
    if out is None:
        return at
    if req.start_point is not None:
        at += _minutes(data, START, terminal_key((first or out).from_terminal), at)
        at += timedelta(minutes=data.rules["departure_buffer_min"])
    if first is None:
        return at
    run = next((r for r in runs_on(first, req.trip_date) if r.depart >= at), None)
    off = run.arrive if run is not None else at + timedelta(minutes=first.minutes or 0)
    return off + _change_time(data, first, out, off)


def validate(plan: PlanDraft, data: ValidationData) -> ValidationResult:
    """PlanDraft 하나를 규칙 6개로 검증한다. 실패 이유는 message_ko 한 문장으로 LLM에 그대로 넘길 수 있다."""
    return _Run(plan, data).run()
