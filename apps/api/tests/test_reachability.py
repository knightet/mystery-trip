"""도착 가능 판정: 못 가는 지역은 빼고, 가기 힘든 지역은 장소를 줄인다. DB·네트워크 없음."""

from dataclasses import replace
from datetime import time

import pytest
from agent_io import PlanDraft, PlanStop

from app.reachability import FEWER_STOPS, Reach, ride_limit, stretch
from app.reachability import judge as judge_data
from app.repo import FakePlaceRepo
from app.repo.places import Departure
from app.services.generate import _fitted, _reachable
from app.services.stub_planner import stub_generate_courses
from app.validator import load_validation_data, validate
from app.validator.rides import plan_rides
from tests.test_generate import body, client, registry, repo  # noqa: F401 (fixture)
from tests.test_validator import req, walk

DAY = "2026-12-22"


def with_times(repo, region, outs, ins, fare=5000):  # noqa: F811
    """그 지역 시각표를 바꾼 저장소. 걸리는 시간은 60분."""
    def fix(t):
        if t.region != region:
            return t
        at = outs if t.direction == "가는 편" else ins
        times = [time.fromisoformat(x) for x in at]
        return replace(t, departures=tuple(Departure(x, 60, fare) for x in times), fare=fare, minutes=60,
                       first_departure=times[0], last_departure=times[-1], last_departure_next_day=False)

    routes = [fix(t) for t in repo.transit_routes()]
    return FakePlaceRepo(repo.places(verified_only=False), repo.holidays(), routes)


def ask(start="09:00", end="20:00", budget=30000, intensity="HARD"):
    return req(DAY, start=start, end=end, budget=budget).model_copy(update={"intensity": intensity})


def judge(region, request, repo):  # noqa: F811
    rides = plan_rides(repo.transit_routes, request.start_region, region, request.end_region)
    return judge_data(load_validation_data(repo, request, region, walk, None), rides.complete)


def between(request, start, end=None):
    return request.model_copy(update={"start_region": start, "end_region": end or start})


def test_staying_in_the_start_region_needs_no_ride(repo):  # noqa: F811
    assert judge("대전", ask(), repo).grade == "EASY"
    assert judge("부여", between(ask(), "부여"), repo).grade == "EASY"


def test_from_outside_daejeon_counts_both_rides(repo):  # noqa: F811
    """공주 → 부여는 대전에서 갈아탄다: 늦게 닿고 차비가 네 번 든다."""
    buyeo = with_times(repo, "부여", ["09:00", "11:00", "13:00"], ["16:00", "17:00", "18:00"])
    gongju = [replace(t, region="공주") for t in repo.transit_routes("부여")]
    routes = [*buyeo.transit_routes(), *gongju]
    both = FakePlaceRepo(repo.places(verified_only=False), repo.holidays(), routes)
    r = with_times(both, "공주", ["17:30", "18:30"], ["09:10"])
    near, far = judge("부여", ask(), r), judge("부여", between(ask(), "공주"), r)
    assert near.fare == 10000 and far.fare == 20000
    assert far.arrive_at > near.arrive_at and far.leave_by < near.leave_by
    assert not judge("부여", between(ask(budget=15000), "공주"), r).ok


def test_one_way_trip_only_needs_that_way(repo):  # noqa: F811
    """부여에서 떠나 부여를 돌고 대전으로: 가는 차가 없어도 된다."""
    r = with_times(repo, "부여", ["07:00"], ["18:00"])
    got = judge("부여", between(ask(), "부여", "대전"), r)
    assert got.ok and got.fare == 5000


def test_no_direct_ride_either_way(repo):  # noqa: F811
    only_out = [t for t in repo.transit_routes() if t.direction == "가는 편"]
    r = judge("부여", ask(), FakePlaceRepo(repo.places(verified_only=False), [], only_out))
    assert r.grade == "NO" and not r.ok


@pytest.mark.parametrize(("outs", "ins", "budget", "why"), [
    (["07:00", "08:00"], ["18:00"], 30000, "떠나는 차가 없다"),  # 출발 시각 뒤에 차가 없음
    (["09:30"], ["19:30"], 30000, "닿는 차가 없다"),  # 귀가 시각 뒤에야 닿음
    (["09:30"], ["18:00"], 9000, "예산"),  # 왕복 10,000원
    (["09:30"], ["12:00"], 30000, "코스를 만들 수 없다"),  # 현지에서 1시간쯤
])
def test_unreachable_reasons(repo, outs, ins, budget, why):  # noqa: F811
    r = judge("부여", ask(budget=budget), with_times(repo, "부여", outs, ins))
    assert r.grade == "NO" and why in r.reason_ko


def test_less_local_time_means_fewer_places(repo):  # noqa: F811
    """막차가 이를수록 그대로 → 장소 줄임 → 못 감 순서로 바뀐다."""
    got = [judge("부여", ask(), with_times(repo, "부여", ["09:00"], [last]))
           for last in ("19:00", "18:00", "17:00", "16:00", "15:00", "14:00", "13:00", "12:00")]
    grades = [r.grade for r in got]
    assert grades == sorted(grades, key=["EASY", "HARD", "NO"].index)
    assert set(grades) == {"EASY", "HARD", "NO"}
    for r in got:
        assert (r.intensity == "HARD") == (r.grade != "HARD")  # 가기 힘들 때만 강도를 낮춘다
        assert r.risk_flags == ([FEWER_STOPS] if r.grade == "HARD" else [])


def test_lightest_request_is_not_marked_as_fewer(repo):  # noqa: F811
    """이미 가장 가벼운 강도면 빠듯해도 줄일 장소가 없다 (HARD여도 표시하지 않는다)."""
    for last in ("18:00", "16:00", "15:00", "14:00", "13:00"):
        r = judge("부여", ask(intensity="RELAXED"), with_times(repo, "부여", ["09:00"], [last]))
        assert r.intensity == "RELAXED" and r.risk_flags == []


def test_same_clock_as_the_validator(repo):  # noqa: F811
    """도착 시각과 터미널에 와야 하는 시각이 검증 엔진과 같다 (시각표 있음·없음)."""
    for r in (repo, with_times(repo, "부여", ["09:20", "10:00"], ["17:00", "18:30", "19:30"])):
        j = judge("부여", ask(), r)
        data = load_validation_data(r, ask(), "부여", walk, None)
        place = r.places(region="부여")[0]
        stops = [PlanStop(place_id=place.id, stay_min=30)]
        res = validate(PlanDraft(region="부여", title="t", stops=stops), data)
        assert res.timeline[0].end_at == j.arrive_at
        back = next(t for t in reversed(res.timeline) if t.to_id == f"terminal:{data.inbound.from_terminal}")
        assert res.leave_last_place_by == j.leave_by - (back.end_at - back.start_at)


def test_fitted_changes_only_the_intensity(repo):  # noqa: F811
    q = ask()
    r = judge("부여", q, with_times(repo, "부여", ["09:00"], ["15:00"]))
    assert r.grade == "HARD"
    assert _fitted(q, r) == q.model_copy(update={"intensity": r.intensity})


# ---------------------------------------------------------------- 코스 만들기
@pytest.fixture
def post(client, monkeypatch):  # noqa: F811
    """지역·시각표를 바꿔 코스를 만들고 (응답, 파이프라인이 받은 (지역, 강도))를 돌려준다."""
    def run(repo, regions, intensity="NORMAL"):  # noqa: F811
        monkeypatch.setenv("DEMO_REGION", regions)
        asked = []

        def spy(request, tools):
            asked.append((tools.region, request.intensity))
            return stub_generate_courses(request, tools)

        client.deps.conn, client.deps.pipeline = repo, spy
        sent = {**body(start="09:00"), "intensity": intensity}
        return client.post("/api/v1/courses/generate", json=sent), asked

    return run


def test_unreachable_region_never_asks_the_ai(post, repo):  # noqa: F811
    res, asked = post(with_times(repo, "부여", ["10:00"], ["12:00"]), "부여")
    assert res.status_code == 422 and res.json()["code"] == "NO_COURSE" and asked == []


def test_unreachable_region_is_skipped_for_one_we_can_reach(post, repo):  # noqa: F811
    res, asked = post(with_times(repo, "부여", ["10:00"], ["12:00"]), "부여,대전")
    assert res.status_code == 200 and {card["region"] for card in res.json()["cards"]} == {"대전"}
    assert "부여" not in {region for region, _ in asked}


def test_hard_region_gets_a_lighter_course_and_a_flag(post, repo):  # noqa: F811
    res, asked = post(with_times(repo, "부여", ["09:00"], ["16:00"]), "부여")
    assert res.status_code == 200 and asked == [("부여", "RELAXED")]
    for card in res.json()["cards"]:
        assert card["risk_flags"] == [FEWER_STOPS] and len(card["places"]) == 3


def test_easy_region_has_no_flag(post, repo):  # noqa: F811
    res, asked = post(with_times(repo, "부여", ["09:00"], ["18:30"]), "부여", "RELAXED")
    assert res.status_code == 200 and asked == [("부여", "RELAXED")]
    assert all(card["risk_flags"] == [] for card in res.json()["cards"])


# ---------------------------------------------------------------- 어림으로 뺀 지역 다시 보기 (12/23)
def test_stretch_only_when_time_is_the_reason():
    short = Reach("부여", "NO", "NORMAL", "현지 시간 부족", tight=True)
    again = stretch(short, "NORMAL")
    assert again.ok and again.intensity == "RELAXED" and again.risk_flags == [FEWER_STOPS]
    assert stretch(short, "RELAXED").risk_flags == []
    assert stretch(replace(short, tight=False), "NORMAL") is None  # 차가 없거나 차비가 넘는다
    assert stretch(Reach("부여", "EASY", "NORMAL", ""), "NORMAL") is None


def test_tight_region_comes_back_only_when_a_course_passes(post, repo, monkeypatch, client):  # noqa: F811
    """어림으로는 모자라도 규칙 조합기 코스가 검증을 통과하면 쓴다. AI는 기다리지 않는다."""
    from app.services import generate as g

    real = g.judge

    def strict(data, complete=True):
        r = real(data, complete)
        return replace(r, grade="NO", tight=True) if data.region == "부여" else r

    monkeypatch.setattr(g, "judge", strict)
    res, asked = post(with_times(repo, "부여", ["09:00"], ["18:30"]), "대전,부여")
    assert res.status_code == 200, res.text
    assert {c["region"] for c in res.json()["cards"]} == {"대전", "부여"}
    assert {region for region, _ in asked} == {"대전"}
    assert res.json()["fallback"] is False
    row = client.deps.store.rows[res.json()["generation_id"]]
    assert all(c["passed"] for c in row["checks"])

    res, _ = post(with_times(repo, "부여", ["10:00"], ["12:00"]), "대전,부여", "RELAXED")  # 정말 안 되는 날
    assert {c["region"] for c in res.json()["cards"]} == {"대전"}


def test_search_stops_when_there_are_enough_regions(repo, client, monkeypatch):  # noqa: F811
    from app.services import generate as g

    seen = []
    easy = Reach("x", "EASY", "RELAXED", "")
    monkeypatch.setattr(g, "judge", lambda data, complete: seen.append(1) or easy)
    monkeypatch.setattr("app.services.stub_planner.stub_generate_courses",
                        lambda request, tools: stub_generate_courses(request, tools))
    monkeypatch.setattr(g, "CARD_COUNT", 1)
    monkeypatch.setattr(g, "SPARE_REGIONS", 0)
    out = _reachable(client.deps, ask(intensity="RELAXED"), repo, ["대전", "부여", "세종"])
    assert list(out.reach) == ["대전"] and len(seen) == 1 and out.ready["대전"]


# ---------------------------------------------------------------- 일정에 비해 먼 지역 (12/23)
def test_shorter_trips_allow_much_less_riding():
    """일정이 짧을수록 비율로도 더 적게 탄다. 아주 짧으면 차를 타지 않는 지역만 남는다."""
    windows = [("09:00", end) for end in ("11:00", "14:00", "16:00", "19:00", "21:00")]
    limits = [ride_limit(ask(*w), 45) for w in windows]
    assert limits[0] == 0 and limits == sorted(limits)
    shares = [m / ((int(e[:2]) - 9) * 60) for m, (_, e) in zip(limits, windows, strict=True)]
    assert shares == sorted(shares) and shares[1] < shares[-1]


def test_too_far_for_the_day_is_dropped_for_good(repo):  # noqa: F811
    """왕복 2시간: 긴 일정에서는 그냥, 짧아지면 먼 편, 더 짧아지면 뺀다 (다시 보지도 않는다)."""
    r = with_times(repo, "부여", ["09:00"], ["13:00", "14:00", "19:00"])
    long, middle, short = (judge("부여", ask(end=end), r) for end in ("20:00", "15:10", "14:10"))
    assert long.ok and long.ride_min == 120 and not long.far
    assert middle.ride_min == 120 and middle.far
    assert short.grade == "NO" and "너무 멀다" in short.reason_ko and stretch(short, "HARD") is None


@pytest.mark.parametrize("near_enough", [True, False])
def test_far_regions_fill_in_only_when_near_ones_run_out(client, monkeypatch, near_enough):  # noqa: F811
    from types import SimpleNamespace

    from agent_io import PlanResult

    from app.services import generate as g

    ride = {"먼곳": 200, "덜먼곳": 150, "가": 10, "나": 20, "다": 30}
    monkeypatch.setattr(g, "plan_rides", lambda *a: SimpleNamespace(complete=True))
    monkeypatch.setattr(g, "build_tools", lambda snap, request, region, travel: g.CourseTools(
        request, region, None, None, None, SimpleNamespace(region=region)))
    monkeypatch.setattr(g, "judge", lambda data, complete: Reach(
        data.region, "EASY", "NORMAL", "", ride_min=ride[data.region], far=ride[data.region] > 100))
    course = PlanDraft(region="x", title="t", stops=[PlanStop(place_id="p", stay_min=30)])
    monkeypatch.setattr("app.services.stub_planner.stub_generate_courses",
                        lambda request, tools: PlanResult(ok=True, plans=[course] * 3, attempts=1))
    snap = SimpleNamespace(transit_routes=None, direct_routes=None)
    regions = ["먼곳", "덜먼곳", "가", "나", *(["다"] if near_enough else [])]
    got = list(_reachable(client.deps, ask(intensity="NORMAL"), snap, regions).reach)
    assert got == (["가", "나", "다"] if near_enough else ["가", "나", "덜먼곳"])  # 가까운 순서로 하나만
