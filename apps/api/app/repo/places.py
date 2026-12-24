"""장소 풀 저장소. 실제 DB(PgPlaceRepo)와 가짜 저장소(FakePlaceRepo)가 같은 모양을 돌려준다.

pytest는 FakePlaceRepo만 쓴다 (네트워크·실제 DB 없이). 서버·스크립트는 get_place_repo()로 받는다.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field, replace
from datetime import date, time
from pathlib import Path
from typing import Protocol

from app.repo.place_names import english_name
from app.repo.place_photos import place_photo

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Hours:
    season: str
    months: tuple[int, ...] | None
    weekdays: tuple[int, ...] | None
    includes_holidays: bool
    always_open: bool
    open_time: time | None
    close_time: time | None
    last_entry: time | None
    last_entry_offset_min: int | None
    area: str | None = None


@dataclass(frozen=True)
class ClosureRule:
    rule_type: str
    weekday: int | None = None
    nth_week: tuple[int, ...] | None = None
    month: int | None = None
    month_days: tuple[int, ...] | None = None
    holiday_names: tuple[str, ...] | None = None
    except_weekdays: tuple[int, ...] | None = None
    start_date: date | None = None
    end_date: date | None = None
    shift_if_holiday: bool = False
    area: str | None = None


@dataclass(frozen=True)
class MissionRow:
    mission_type: str
    prompt: str
    accepted_answers: tuple[str, ...] | None
    answer_verified: bool
    min_party: int | None = None
    photo_check_question: str | None = None  # 사진 판정 질문 "이 사진에 ○○가 나오는가" (B9-1)


@dataclass(frozen=True)
class Place:
    id: str
    name: str
    region: str
    categories: tuple[str, ...]
    status: str
    hidden_level: int | None
    indoor: bool
    local_shop: bool
    stay_min: int | None
    fee_adult: int | None
    lat: float | None
    lng: float | None
    open_all_year: bool | None
    tag_material: str | None = None
    sub_tags: tuple[str, ...] = ()  # 노션 세부 태그 (키워드 태그 템플릿 재료, B9)
    time_slots: tuple[str, ...] = ()  # 노션 '시간대' (낮·해 질 녘·밤). 낮이 없으면 해 진 뒤에만 (검증 HOURS)
    story: str | None = None
    nearest_stop: str | None = None
    kakao_place_id: str | None = None
    kakao_place_url: str | None = None
    hours: tuple[Hours, ...] = ()
    closures: tuple[ClosureRule, ...] = ()
    missions: tuple[MissionRow, ...] = ()
    name_en: str | None = None  # data/place_names_en.csv (영어 여행 화면용)
    photo_url: str | None = None  # data/place_photos.csv (도착한 뒤에만 보인다)


@dataclass(frozen=True)
class Holiday:
    date: date
    name: str
    holiday_key: str


@dataclass(frozen=True)
class Departure:
    """시각표 한 편 (transit_routes.departures). days가 없으면 매일, 있으면 그 요일에만 ("월화수목금")."""

    at: time
    minutes: int | None = None
    fare: int | None = None
    kind: str | None = None
    days: str | None = None


@dataclass(frozen=True)
class TransitRoute:
    region: str
    direction: str
    mode: str
    from_terminal: str
    to_terminal: str
    minutes: int | None
    fare: int | None
    fare_is_estimate: bool
    first_departure: time | None
    last_departure: time | None
    last_departure_next_day: bool
    headway_note: str | None = None
    departures: tuple[Departure, ...] = ()  # 비어 있으면 시각표를 모르는 노선
    from_region: str | None = None  # 직행(direct_routes)만: 떠나는 지역. 그때 region은 닿는 지역이다


class PlaceRepo(Protocol):
    def places(self, region: str | None = None, verified_only: bool = True) -> list[Place]: ...
    def place(self, place_id: str) -> Place | None: ...
    def holidays(self) -> list[Holiday]: ...
    def transit_routes(self, region: str | None = None) -> list[TransitRoute]: ...
    def direct_routes(self, a: str | None = None, b: str | None = None) -> list[TransitRoute]:
        """대전을 거치지 않고 a에서 b로 바로 가는 차 (서울은 대전행도). 안 주면 모두."""
        ...


# ---------------------------------------------------------------- 바꾸기 도우미
def _t(v) -> time | None:
    if v is None or isinstance(v, time):
        return v
    hh, mm = map(int, str(v)[:5].split(":"))
    return time(23, 59) if hh >= 24 else time(hh, mm)  # '24:00'(자정 마감)은 23:59로 본다


def _d(v) -> date | None:
    if v is None or isinstance(v, date):
        return v
    return date.fromisoformat(str(v))


def _tup(v):
    return tuple(v) if v else None


def hours_from(r: dict) -> Hours:
    return Hours(
        season=r["season"], months=_tup(r.get("months")), weekdays=_tup(r.get("weekdays")),
        includes_holidays=bool(r.get("includes_holidays")), always_open=bool(r.get("always_open")),
        open_time=_t(r.get("open_time")), close_time=_t(r.get("close_time")),
        last_entry=_t(r.get("last_entry")), last_entry_offset_min=r.get("last_entry_offset_min"),
        area=r.get("area"),
    )


def closure_from(r: dict) -> ClosureRule:
    return ClosureRule(
        rule_type=r["rule_type"], weekday=r.get("weekday"), nth_week=_tup(r.get("nth_week")),
        month=r.get("month"), month_days=_tup(r.get("month_days")),
        holiday_names=_tup(r.get("holiday_names")),
        except_weekdays=_tup(r.get("except_weekdays")), start_date=_d(r.get("start_date")),
        end_date=_d(r.get("end_date")), shift_if_holiday=bool(r.get("shift_if_holiday")), area=r.get("area"),
    )


def mission_from(r: dict) -> MissionRow:
    return MissionRow(mission_type=r["mission_type"], prompt=r["prompt"],
                      accepted_answers=_tup(r.get("accepted_answers")),
                      answer_verified=bool(r.get("answer_verified")), min_party=r.get("min_party"),
                      photo_check_question=r.get("photo_check_question"))


def place_from(p: dict, hours=(), closures=(), missions=()) -> Place:
    return Place(
        id=str(p["id"]), name=p["name"], region=p["region"], categories=tuple(p["categories"]),
        status=p["status"], hidden_level=p.get("hidden_level"), indoor=bool(p.get("indoor")),
        local_shop=bool(p.get("local_shop")), stay_min=p.get("stay_min"), fee_adult=p.get("fee_adult"),
        lat=float(p["lat"]) if p.get("lat") is not None else None,
        lng=float(p["lng"]) if p.get("lng") is not None else None,
        open_all_year=p.get("open_all_year"), tag_material=p.get("tag_material"), story=p.get("story"),
        sub_tags=tuple(p.get("sub_tags") or ()), time_slots=tuple(p.get("time_slots") or ()),
        nearest_stop=p.get("nearest_stop"), kakao_place_id=p.get("kakao_place_id"),
        kakao_place_url=p.get("kakao_place_url"),
        hours=tuple(hours_from(h) for h in hours), closures=tuple(closure_from(c) for c in closures),
        missions=tuple(mission_from(m) for m in missions),
        name_en=english_name(p["region"], p["name"]),
        photo_url=place_photo(p["region"], p["name"]),
    )


def transit_from(t: dict) -> TransitRoute:
    return TransitRoute(
        region=t["region"], direction=t["direction"], mode=t["mode"], from_terminal=t["from_terminal"],
        to_terminal=t["to_terminal"], minutes=t.get("minutes"), fare=t.get("fare"),
        fare_is_estimate=bool(t.get("fare_is_estimate")), first_departure=_t(t.get("first_departure")),
        last_departure=_t(t.get("last_departure")),
        last_departure_next_day=bool(t.get("last_departure_next_day")), headway_note=t.get("headway_note"),
        departures=tuple(
            Departure(_t(d["at"]), d.get("min"), d.get("fare"), d.get("kind"), d.get("days"))
            for d in t.get("departures") or []),
    )


def direct_from(t: dict) -> TransitRoute:
    """direct_routes 한 행. 방향이 from→to 하나라 늘 '가는 편'으로 읽는다."""
    row = {**t, "region": t["to_region"], "direction": "가는 편"}
    return replace(transit_from(row), from_region=t["from_region"])


# ---------------------------------------------------------------- 가짜 저장소
@dataclass
class FakePlaceRepo:
    """테스트·DB 없는 개발용. JSON 파일 모양은 tests/fixtures/places_dev.json 참고."""

    _places: list[Place] = field(default_factory=list)
    _holidays: list[Holiday] = field(default_factory=list)
    _transit: list[TransitRoute] = field(default_factory=list)
    _direct: list[TransitRoute] = field(default_factory=list)

    @classmethod
    def from_json(cls, path: Path) -> FakePlaceRepo:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(
            [place_from(p, p.get("hours", ()), p.get("closures", ()), p.get("missions", ()))
             for p in data.get("places", [])],
            [Holiday(_d(h["date"]), h["name"], h["holiday_key"]) for h in data.get("holidays", [])],
            [transit_from(t) for t in data.get("transit_routes", [])],
            [direct_from(t) for t in data.get("direct_routes", [])],
        )

    def places(self, region=None, verified_only=True):
        return [p for p in self._places
                if (region is None or p.region == region) and (not verified_only or p.status == "검증완료")]

    def place(self, place_id):
        return next((p for p in self._places if p.id == place_id), None)

    def holidays(self):
        return list(self._holidays)

    def transit_routes(self, region=None):
        return [t for t in self._transit if region is None or t.region == region]

    def direct_routes(self, a=None, b=None):
        return [t for t in self._direct if a in (None, t.from_region) and b in (None, t.region)]


# ---------------------------------------------------------------- 실제 DB
class PgPlaceRepo:
    """Supabase. 부를 때마다 짧게 연결한다 (v0 규모: 장소 100여 곳)."""

    def __init__(self, connect=None):
        from app.db import connect as default_connect

        self._connect = connect or default_connect

    def _load(self, where: str, params: list) -> list[Place]:
        with self._connect() as conn:
            rows = conn.execute(f"select * from places {where} order by region, name", params).fetchall()
            if not rows:
                return []
            ids = [r["id"] for r in rows]
            hours = conn.execute("select * from place_hours where place_id = any(%s)", [ids]).fetchall()
            rules = conn.execute("select * from closure_rules where place_id = any(%s)", [ids]).fetchall()
            missions = conn.execute("select * from place_missions where place_id = any(%s)", [ids]).fetchall()
        by = {"h": {}, "c": {}, "m": {}}
        for key, items in (("h", hours), ("c", rules), ("m", missions)):
            for it in items:
                by[key].setdefault(it["place_id"], []).append(it)
        return [place_from(r, by["h"].get(r["id"], []), by["c"].get(r["id"], []), by["m"].get(r["id"], []))
                for r in rows]

    def places(self, region=None, verified_only=True):
        conds, params = [], []
        if region:
            conds.append("region = %s")
            params.append(region)
        if verified_only:
            conds.append("status = '검증완료'")
        return self._load(("where " + " and ".join(conds)) if conds else "", params)

    def place(self, place_id):
        got = self._load("where id = %s", [place_id])
        return got[0] if got else None

    def holidays(self):
        with self._connect() as conn:
            rows = conn.execute("select date, name, holiday_key from holidays order by date").fetchall()
        return [Holiday(r["date"], r["name"], r["holiday_key"]) for r in rows]

    def transit_routes(self, region=None):
        with self._connect() as conn:
            rows = conn.execute("select * from transit_routes where %s::text is null or region = %s",
                                [region, region]).fetchall()
        return [transit_from(r) for r in rows]

    def direct_routes(self, a=None, b=None):
        with self._connect() as conn:
            rows = conn.execute(
                "select * from direct_routes where (%s::text is null or from_region = %s)"
                " and (%s::text is null or to_region = %s)", [a, a, b, b]).fetchall()
        return [direct_from(r) for r in rows]


def get_place_repo() -> PlaceRepo:
    """DATABASE_URL이 있으면 실제 DB, 없으면 개발용 가짜 데이터 (경고를 남긴다)."""
    from app.db import database_url
    from app.paths import REPO_ROOT

    if database_url():
        return PgPlaceRepo()
    dev = REPO_ROOT / "apps" / "api" / "tests" / "fixtures" / "places_dev.json"
    log.warning("DATABASE_URL이 없어 가짜 장소 데이터(%s)를 씁니다. 실제 장소가 아닙니다.", dev.name)
    return FakePlaceRepo.from_json(dev)
