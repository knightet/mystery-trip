"""버스가 드문 장소의 이동 시간 (12/23): 어림값 대신 시·군이 공개한 버스 시각. 네트워크·DB 없이 돈다."""

import json
from datetime import date, datetime, time, timedelta

import pytest

from app.config import rules
from app.transit import TravelService, load_terminal_points
from app.transit.local_bus import LOCAL_BUS_JSON, LocalBus, load_local_buses
from app.validator import TravelUnavailable
from app.validator.engine import _Run

TOWN = "terminal:읍내"
POINTS = {TOWN: (36.00, 127.60), "역": (36.02, 127.60), "계곡": (35.90, 127.70), "폭포": (35.93, 127.67),
          "계곡 옆": (35.9005, 127.7005), "시장": (36.03, 127.63)}
WALK = rules()["estimate"]["bus_walk_min"]


def at(hhmm: str, day: int = 24) -> datetime:
    return datetime.fromisoformat(f"2026-12-{day}T{hhmm}:00+09:00")


def bus(**kw) -> LocalBus:
    base = dict(town=TOWN, out=(time(9, 0), time(13, 0)), back=(time(10, 0), time(15, 0), time(18, 0)),
                end_min=40, ride={"계곡": 40, "폭포": 25}, walk={"계곡": WALK, "폭포": WALK},
                fare=rules()["estimate"]["city_bus_fare"])
    return LocalBus(**{**base, **kw})


def service(*buses) -> TravelService:
    return TravelService(points=POINTS, rules=rules(), local_buses=list(buses or (bus(),)))


def test_waits_for_the_next_real_bus():
    leg = service().get_travel(TOWN, "계곡", at("09:30"))
    assert leg.arrive_at == at("13:00") + timedelta(minutes=40 + WALK)
    assert leg.minutes == 210 + 40 + WALK
    assert (leg.mode, leg.fare, leg.is_estimate) == ("시내버스", rules()["estimate"]["city_bus_fare"], True)


def test_way_back_walks_to_the_stop_first():
    svc = service()
    assert svc.get_travel("계곡", TOWN, at("14:40")).arrive_at == at("15:40")
    # 정류장까지 걷는 사이에 15:00 차가 떠난다
    assert svc.get_travel("계곡", TOWN, at("14:50")).arrive_at == at("18:40")


def test_bus_passes_a_middle_stop_later_than_the_end():
    # 종점 15:00 → 폭포는 15분 뒤에 지나간다
    assert service().get_travel("폭포", TOWN, at("15:00")).arrive_at == at("15:40")


def test_between_two_places_on_the_same_bus():
    svc = service()
    assert svc.get_travel("폭포", "계곡", at("12:00")).arrive_at == at("13:40")
    assert svc.get_travel("계곡", "폭포", at("14:00")).arrive_at == at("15:15")


def test_no_bus_left_means_no_way():
    svc = service()
    with pytest.raises(TravelUnavailable):
        svc.get_travel(TOWN, "계곡", at("13:01"))
    with pytest.raises(TravelUnavailable):
        svc.get_travel("계곡", TOWN, at("17:50"))


def test_uses_the_timetable_of_that_day():
    svc = service(bus(valid_until=date(2026, 12, 31)),
                  bus(out=(time(11, 0),), valid_from=date(2027, 1, 1)))
    assert svc.get_travel(TOWN, "계곡", at("08:00")).arrive_at == at("09:40") + timedelta(minutes=WALK)
    new_year = datetime.fromisoformat("2027-01-02T08:00:00+09:00")
    assert svc.get_travel(TOWN, "계곡", new_year).minutes == 220 + WALK


def test_far_stop_walks_longer_both_ways():
    svc = service(bus(ride={"계곡": 40}, walk={"계곡": 35}))
    assert svc.get_travel(TOWN, "계곡", at("08:50")).arrive_at == at("10:15")
    assert svc.get_travel("계곡", TOWN, at("14:30")).arrive_at == at("18:40")


def test_starts_from_another_place_through_town():
    svc = service()
    into_town = TravelService(points=POINTS, rules=rules()).get_travel("역", TOWN, at("08:00"))
    assert into_town.arrive_at <= at("09:00")
    leg = svc.get_travel("역", "계곡", at("08:00"))
    assert leg.arrive_at == at("09:40") + timedelta(minutes=WALK)
    assert leg.fare == into_town.fare + bus().fare  # 시내까지 버스비도 더한다


def test_picks_the_line_that_arrives_first():
    slow, quick = bus(), bus(out=(time(10, 0),), ride={"계곡": 30}, end_min=30, fare=5700)
    leg = service(slow, quick).get_travel(TOWN, "계곡", at("09:30"))
    assert (leg.arrive_at, leg.fare) == (at("10:30") + timedelta(minutes=WALK), 5700)


def test_walk_and_ordinary_places_stay_the_same():
    plain = TravelService(points=POINTS, rules=rules())
    for a, b in (("계곡", "계곡 옆"), ("역", "시장"), (TOWN, "시장")):
        assert service().get_travel(a, b, at("20:00")) == plain.get_travel(a, b, at("20:00"))


class _Data:
    def __init__(self, travel):
        self.travel = travel


def leave_by(travel, here, deadline, took):
    run = _Run.__new__(_Run)
    run.data, run.day = _Data(travel), deadline.date()
    return run.leave_by(here, TOWN, deadline, took)


def test_leave_by_follows_the_last_usable_bus():
    # 14:40에 떠나면 60분이 걸린다. 17:00까지 닿으려면 15:00 차를 타야 하므로 16:00에 떠나면 늦는다
    svc = service()
    assert leave_by(svc, "계곡", at("17:00"), timedelta(minutes=60)) == at("15:00") - timedelta(minutes=WALK)


def test_no_bus_back_is_a_failure_not_an_unknown_way():
    run = _Run.__new__(_Run)
    run.data = _Data(service())
    assert run.known_way("계곡", TOWN, at("22:00"), "마지막 장소에서 읍내까지")


def test_leave_by_is_unchanged_for_ordinary_places():
    svc = service()
    took = svc.get_travel("시장", TOWN, at("15:00")).arrive_at - at("15:00")
    assert leave_by(svc, "시장", at("17:00"), took) == at("17:00") - took


# ---------- 파일 ----------

def test_reads_the_file(tmp_path):
    row = {"region": "가", "line": "나", "town": "읍내", "town_walk_min": 10, "end_min": 45,
           "places": [{"name": "계곡", "min": 40, "walk_min": 30}, {"name": "없는 곳", "min": 5}],
           "out": ["09:00"], "back": ["10:00"], "source_url": "https://x", "checked_at": "2026-12-23"}
    path = tmp_path / "local_bus.json"
    path.write_text(json.dumps([row], ensure_ascii=False), encoding="utf-8")
    [got] = load_local_buses({("가", "계곡"): "계곡"}, POINTS, rules(), path)
    # 터미널에서 타는 곳까지 걷는 10분은 일찍 떠나고 늦게 닿는 것으로 더한다
    assert (got.out, got.ride, got.end_min, got.walk) == ((time(8, 50),), {"계곡": 50}, 55, {"계곡": 30})
    path.write_text(json.dumps([{**row, "source_url": ""}], ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="출처"):
        load_local_buses({}, POINTS, rules(), path)


def test_committed_file_is_complete():
    """출처·날짜·타는 곳 좌표가 있고, 장소 이름을 다 읽는다."""
    rows = json.loads(LOCAL_BUS_JSON.read_text(encoding="utf-8"))
    names = {(r["region"], p["name"]) for r in rows for p in r["places"]}
    terminals = load_terminal_points()
    spot = {f"{a}/{b}": (36.0, 127.0) for a, b in names}
    buses = load_local_buses({n: f"{n[0]}/{n[1]}" for n in names}, {**terminals, **spot}, rules())
    assert len(buses) == len(rows)
    assert all(b.out and b.back for b in buses)
    assert all(r["note"] for r in rows)


def test_only_rare_places_follow_the_timetable():
    """보통 구간은 '떠나야 할 시각'을 찾느라 이동 시간을 다시 묻지 않는다 (TMAP 호출 보호)."""
    svc = service()
    assert svc.follows_timetable("계곡", TOWN) and not svc.follows_timetable("시장", TOWN)
