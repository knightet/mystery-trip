"""교통편 시각표: 실제로 떠나는 차에 맞춰 일정을 짠다. DB·네트워크 없이 돈다."""

from dataclasses import replace
from datetime import date, time, timedelta

import pytest

from app.config import rules
from app.paths import REPO_ROOT
from app.repo.places import Departure, transit_from
from app.services.cards import outbound_bus, return_bus
from app.timetable import runs_on
from app.validator import validate
from tests.test_validator import pid, repo, req, rules_of, walk  # noqa: F401 (repo는 fixture)

DAY = "2026-12-23"  # 수요일


def go(repo, request, outs, ins, stay=60):  # noqa: F811
    from agent_io import PlanDraft, PlanStop

    from app.validator import load_validation_data

    data = load_validation_data(repo, request, "부여", walk, None)
    data.outbound = replace(data.outbound, departures=tuple(outs))
    data.inbound = replace(data.inbound, departures=tuple(ins))
    plan = PlanDraft(region="부여", title="t", stops=[PlanStop(place_id=pid(repo, "궁남지"), stay_min=stay)])
    return validate(plan, data), data


def hm(t):
    return f"{t:%H:%M}"


OUTS = [Departure(time(8, 55), 65, 6100), Departure(time(9, 45), 65, 7000)]
INS = [Departure(time(12, 20), 60, 6100), Departure(time(13, 43), 60, 6500), Departure(time(20, 30), 60)]


def test_first_ride_is_the_next_real_departure(repo):  # noqa: F811
    res, data = go(repo, req(DAY, start="09:00"), OUTS, INS)
    assert res.passed
    bus = outbound_bus(res, data.outbound)
    assert bus["depart_at"][11:16] == "09:45" and bus["arrive_at"][11:16] == "10:50"
    assert bus["fare"] == 7000  # 그 차의 요금


def test_return_ride_is_a_real_departure_with_time_to_board(repo):  # noqa: F811
    res, data = go(repo, req(DAY, start="09:00"), OUTS, INS)
    # 10:50 도착 +10 +15 → 11:15~12:15 → 터미널 12:30. 12:20 차는 이미 떠났고 다음은 13:43
    back = return_bus(res, data.inbound)
    assert back["planned_depart_at"][11:16] == "13:43" and back["fare"] == 6500
    assert res.cost.transit == 7000 + 6500


def test_boarding_margin(repo):  # noqa: F811
    """터미널에 닿자마자 떠나는 차는 타지 못한 것으로 본다."""
    margin = rules()["transfer_buffer_min"]
    for gap, expect in ((margin - 1, "13:43"), (margin, None)):
        near = (12 * 60 + 30 + gap) // 60, (12 * 60 + 30 + gap) % 60
        res, data = go(repo, req(DAY), OUTS, [Departure(time(*near), 60), *INS[1:]])
        got = return_bus(res, data.inbound)["planned_depart_at"][11:16]
        assert got == (expect or f"{near[0]:02}:{near[1]:02}")


def test_leave_by_catches_the_last_ride_that_arrives_in_time(repo):  # noqa: F811
    res, _ = go(repo, req(DAY, end="15:00"), OUTS, INS)
    assert res.passed
    # 15:00 안에 닿는 마지막 차 13:43 → 10분 전 13:33까지 터미널 → 걷기 15분
    assert hm(res.leave_last_place_by) == "13:18"


def test_last_bus_buffer_still_applies(repo):  # noqa: F811
    res, _ = go(repo, req(DAY, end="23:00"), OUTS, INS)
    assert hm(res.leave_last_place_by + timedelta(minutes=15 + rules()["return_buffer_min"])) == "20:30"


def test_too_late_for_the_last_ride_home_fails(repo):  # noqa: F811
    res, _ = go(repo, req(DAY, end="15:00"), OUTS, INS, stay=150)
    assert rules_of(res) == [("RETURN", "DROP_PLACE")]
    assert "13:43" in res.failures[0].message_ko


def test_no_ride_arrives_in_time_fails(repo):  # noqa: F811
    res, _ = go(repo, req(DAY, end="15:00"), OUTS, [INS[-1]])
    assert ("RETURN", "DROP_PLACE") in rules_of(res)


def test_no_departure_left_today_fails(repo):  # noqa: F811
    res, _ = go(repo, req(DAY, start="10:00"), OUTS, INS)
    assert ("TRAVEL", "START_EARLIER") in rules_of(res)


def test_runs_follow_weekdays_and_order(repo):  # noqa: F811
    _, data = go(repo, req(DAY), OUTS, INS)
    route = replace(data.outbound, departures=(
        Departure(time(9, 19), days="토"), Departure(time(7, 0), days="월화수목금"), Departure(time(8, 0))))
    assert [hm(r.depart) for r in runs_on(route, date(2026, 12, 23))] == ["07:00", "08:00"]
    assert [hm(r.depart) for r in runs_on(route, date(2026, 12, 26))] == ["08:00", "09:19"]
    assert runs_on(route, date(2026, 12, 23))[0].fare == route.fare  # 편 요금이 없으면 노선 요금


def test_without_timetable_nothing_changes(repo):  # noqa: F811
    res, data = go(repo, req(DAY, start="09:00"), [], [])
    assert outbound_bus(res, data.outbound)["depart_at"][11:16] == "09:00"


def test_transit_from_reads_the_db_column():
    row = {"region": "영동", "direction": "가는 편", "mode": "KTX·열차", "from_terminal": "대전역",
           "to_terminal": "영동역",
           "departures": [{"at": "09:28", "min": 32, "fare": 2900, "kind": "무궁화"}]}
    assert transit_from(row).departures == (Departure(time(9, 28), 32, 2900, "무궁화"),)
    assert transit_from({**row, "departures": None}).departures == ()


@pytest.fixture
def scripts_path(monkeypatch):
    """scripts/는 저장소 루트에 있다 (pytest는 apps/api에서 돈다)."""
    monkeypatch.syspath_prepend(str(REPO_ROOT))


def test_seed_file_is_well_formed(scripts_path):
    from scripts.ingest.transit_timetable import columns, load

    rows = load()
    assert len(rows) == 44  # 지역 22곳 x 가는 편·오는 편
    young = next(r for r in rows if r["region"] == "영동" and r["direction"] == "가는 편")
    got = columns(young)
    assert (got["first_departure"], got["last_departure"], got["daily_count"]) == ("05:22", "22:00", 24)
    assert got["fare"] == 2900 and not got["fare_is_estimate"]


def test_ride_home_from_buyeo_has_its_own_minutes(scripts_path):
    """논산을 거쳐 와서 가는 편(90분)보다 오래 걸린다. 짧게 잡으면 귀가 시각을 넘긴다."""
    from scripts.ingest.transit_timetable import columns, load

    out, back = (columns(next(r for r in load() if r["region"] == "부여" and r["direction"] == d))
                 for d in ("가는 편", "오는 편"))
    assert back["minutes"] == 101 > out["minutes"]
    assert "공식 값이 아니" in back["note"]


@pytest.mark.parametrize("bad", [{"departures": []}, {"source_url": None}])
def test_seed_needs_source_and_times(tmp_path, scripts_path, bad):
    import json

    from scripts.ingest.transit_timetable import SEED, load

    row = json.loads(SEED.read_text(encoding="utf-8"))[0] | bad
    f = tmp_path / "t.json"
    f.write_text(json.dumps([row], ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError):
        load(f)
