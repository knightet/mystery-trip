"""그 날짜에 장소가 여는지, 연다면 몇 시부터 몇 시까지인지 (B7 후보 거르기, B5 검증이 같이 쓴다).

규칙 근거: docs/schema_draft.md 2·3장 (place_hours, closure_rules). 숫자는 rules.json에서만 읽는다.
구역(area)만 해당하는 행·규칙은 장소 전체 판단에 쓰지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from app.clock import KST
from app.repo.places import ClosureRule, Holiday, Hours, Place


@dataclass(frozen=True)
class Window:
    open_at: datetime
    close_at: datetime
    last_entry_at: datetime | None


@dataclass(frozen=True)
class DayStatus:
    is_open: bool
    reason: str | None  # 닫힘 이유 (CLOSED / HOURS_UNKNOWN), 열면 None
    message_ko: str | None
    always_open: bool
    windows: tuple[Window, ...]
    closure_known: bool  # False = 휴무 규칙 모름 (open_all_year NULL)


class HolidayCalendar:
    def __init__(self, holidays: list[Holiday]):
        self._by_date = {h.date: h for h in holidays}

    def is_holiday(self, d: date) -> bool:
        return d in self._by_date

    def key(self, d: date) -> str | None:
        h = self._by_date.get(d)
        return h.holiday_key if h else None


def _iso_wd(d: date) -> int:
    return d.isoweekday()  # 1=월 … 7=일


def _closed_by(rule: ClosureRule, d: date, cal: HolidayCalendar) -> bool:
    wd = _iso_wd(d)
    t = rule.rule_type
    if t == "weekday":
        if wd == rule.weekday:
            return not (rule.shift_if_holiday and cal.is_holiday(d))
        if rule.shift_if_holiday and not cal.is_holiday(d):
            # 그 요일이 공휴일이라 쉬지 못했으면, 공휴일이 끝난 다음 첫날에 쉰다
            k = 1
            while k <= 7 and cal.is_holiday(d - timedelta(days=k)):
                if _iso_wd(d - timedelta(days=k)) == rule.weekday:
                    return True
                k += 1
        return False
    if t == "nth_weekday":
        return wd == rule.weekday and ((d.day - 1) // 7 + 1) in (rule.nth_week or ())
    if t == "month_days":
        return d.day in (rule.month_days or ())
    if t == "fixed_date":
        return d.month == rule.month and d.day in (rule.month_days or ())
    if t == "holiday":
        return cal.is_holiday(d) and wd not in (rule.except_weekdays or ())
    if t == "after_holiday":
        return cal.is_holiday(d - timedelta(days=1)) and not cal.is_holiday(d)
    if t == "named_holiday":
        return cal.key(d) in (rule.holiday_names or ())
    if t == "date_range":
        return rule.start_date is not None and rule.start_date <= d <= (rule.end_date or rule.start_date)
    return False


def _months_of(h: Hours, winter_months: list[int]) -> set[int]:
    if h.months:
        return set(h.months)
    if h.season == "동절기":
        return set(winter_months)
    if h.season == "하절기":
        return set(range(1, 13)) - set(winter_months)
    return set(range(1, 13))


def _rows_for_day(hours: list[Hours], d: date, cal: HolidayCalendar, winter_months: list[int]) -> list[Hours]:
    """includes_holidays 행(공휴일) → weekdays가 맞는 행 → weekdays NULL 행 순서 (schema_draft 2장)."""
    rows = [h for h in hours if d.month in _months_of(h, winter_months)]
    if cal.is_holiday(d):
        hol = [h for h in rows if h.includes_holidays]
        if hol:
            return hol
    exact = [h for h in rows if h.weekdays and _iso_wd(d) in h.weekdays]
    if exact:
        return exact
    return [h for h in rows if not h.weekdays]


def _at(d: date, t: time) -> datetime:
    return datetime.combine(d, t, tzinfo=KST)


def day_status(place: Place, d: date, cal: HolidayCalendar, rules: dict) -> DayStatus:
    known = place.open_all_year is not None
    for rule in place.closures:
        if rule.area is None and _closed_by(rule, d, cal):
            return DayStatus(False, "CLOSED", f"{place.name}은(는) {d.isoformat()}에 쉰다", False, (), known)

    hours = [h for h in place.hours if h.area is None]
    if any(h.always_open for h in hours):
        return DayStatus(True, None, None, True, (), known)
    rows = [h for h in _rows_for_day(hours, d, cal, rules["winter_months"]) if h.open_time and h.close_time]
    if not rows:
        return DayStatus(False, "HOURS_UNKNOWN", f"{place.name}의 {d.isoformat()} 운영시간을 모른다",
                         False, (), known)

    default_min = rules["last_entry_default_min"]
    last_close = max(h.close_time for h in rows)
    windows = []
    for h in sorted(rows, key=lambda x: x.open_time):
        open_at, close_at = _at(d, h.open_time), _at(d, h.close_time)
        if h.last_entry:
            last = _at(d, h.last_entry)
        elif h.close_time == last_close:
            last = close_at - timedelta(minutes=h.last_entry_offset_min or default_min)
        else:
            last = None  # 브레이크 앞 구간: 입장 마감 대신 닫는 시각을 본다
        windows.append(Window(open_at, close_at, last))
    return DayStatus(True, None, None, False, tuple(windows), known)
