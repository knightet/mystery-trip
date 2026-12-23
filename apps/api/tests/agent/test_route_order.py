"""route_order(방문 순서 최적화) 테스트. 가짜 도구, 네트워크·DB 없음.

장소는 한 줄 위(경도)에 놓는다. 가짜 검증 도구의 이동 시간은 칸 차이 x 10분이고 뒤로 가면 5분이 더 든다
(앞으로 가는 순서가 더 빠르다). 직선거리는 좌표로, 이동 시간은 검증 결과 timeline으로만 잰다.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from agent_io import (
    Candidate,
    PlanDraft,
    PlanStop,
    TimelineItem,
    ValidationCost,
    ValidationFailure,
    ValidationResult,
)

from app.agent.llm import FakeLLMClient
from app.agent.pipeline import render_trace, run_generation
from app.agent.route_order import choose_order, move_seconds
from app.clock import KST
from tests.agent.conftest import answer, disjoint_plans
from tests.agent.fake_tools import FakeTools

FOOD = "맛집·카페"
HIST, ART, NATURE, REST = "역사·유산", "전시·예술", "자연·풍경", "쉼·힐링"
START = datetime(2026, 12, 23, 10, 30, tzinfo=KST)


def cand(pid: str, x: float, cat: str, name: str | None = None) -> Candidate:
    return Candidate(
        place_id=pid, name=name or f"장소{pid}", region="공주", categories=[cat], hidden_level=1,
        indoor=False, local_shop=False, stay_min=90, fee_adult=0, lat=36.3, lng=127.0 + x * 0.01,
        open_windows=[], always_open=True, score=1.0,
    )


class LineTools:
    """validate_plan 가짜: 좌표 위치(칸)로 이동 시간을 만든다. fail(순서 id 튜플)이 참이면 실패."""

    def __init__(
        self,
        cands: dict[str, Candidate],
        xs: dict[str, float],
        fail: Callable[[tuple[str, ...]], bool] | None = None,
    ):
        self.cands, self.xs, self.fail = cands, xs, fail
        self.calls: list[tuple[str, ...]] = []

    def validate_plan(self, plan: PlanDraft) -> ValidationResult:
        ids = tuple(s.place_id for s in plan.stops)
        self.calls.append(ids)
        at = START
        timeline: list[TimelineItem] = []
        for i, stop in enumerate(plan.stops):
            if i:
                a, b = self.xs[ids[i - 1]], self.xs[ids[i]]
                end = at + timedelta(minutes=abs(b - a) * 10 + (5 if b < a else 0))
                timeline.append(TimelineItem(kind="MOVE", from_id=ids[i - 1], to_id=ids[i], mode="bus",
                                             start_at=at, end_at=end, is_estimate=True))
                at = end
            end = at + timedelta(minutes=stop.stay_min)
            timeline.append(
                TimelineItem(kind="STAY", place_id=stop.place_id, start_at=at, end_at=end, is_estimate=False)
            )
            at = end
        failures = (
            [ValidationFailure(rule="HOURS", place_id=ids[0], message_ko="시간 실패", fix_hint="REORDER")]
            if self.fail and self.fail(ids) else []
        )
        return ValidationResult(
            passed=not failures, failures=failures, timeline=timeline,
            cost=ValidationCost(transit=0, admission=0, food_estimate=0, total=0, is_estimate=True),
            leave_last_place_by=at, return_alert_at=at - timedelta(minutes=30),
        )


def setup(spec: list[tuple[str, float, str]], names: dict[str, str] | None = None, fail=None):
    names = names or {}
    cands = {p: cand(p, x, cat, names.get(p)) for p, x, cat in spec}
    xs = {p: x for p, x, _ in spec}
    return cands, LineTools(cands, xs, fail)


def plan_of(order: str) -> PlanDraft:
    return PlanDraft(region="공주", title="코스", stops=[PlanStop(place_id=p, stay_min=90) for p in order])


def run(order: str, cands, tools, **kw):
    p = plan_of(order)
    return choose_order(p, tools.validate_plan(p), cands, tools.validate_plan, **kw)


def ids(choice) -> str:
    return "".join(s.place_id for s in choice.plan.stops)


def move_min(choice) -> int:
    return move_seconds(choice.check) // 60


# A0 B1 C2 D3, 카테고리는 모두 다르다
LINE = [("A", 0, HIST), ("B", 1, ART), ("C", 2, NATURE), ("D", 3, REST)]


def test_zigzag_order_becomes_shorter_order():
    cands, tools = setup(LINE)
    c = run("ACBD", cands, tools)  # 이동 20+15+20 = 55분
    assert ids(c) == "ABCD" and move_min(c) == 30
    assert c.check.passed
    assert [s.stay_min for s in c.plan.stops] == [90] * 4  # 머무는 시간은 그대로
    assert c.reorder["before"] == [{"place_id": p, "name": f"장소{p}"} for p in "ACBD"]
    assert [s["place_id"] for s in c.reorder["after"]] == list("ABCD")
    assert c.reorder["before_move_min"] == 55 and c.reorder["after_move_min"] == 30
    assert c.reorder["before_passed"] is True


def test_already_shortest_order_is_kept():
    cands, tools = setup(LINE)
    p = plan_of("ABCD")
    orig = tools.validate_plan(p)
    c = choose_order(p, orig, cands, tools.validate_plan)
    assert c.plan is p and c.check is orig and c.reorder is None


class _FromStation(LineTools):
    """역이 station 자리에 있어 오가는 길이 있다. late는 문을 늦게 여는 장소와 여는 시각."""

    def __init__(self, cands, xs, station, late=None):
        super().__init__(cands, xs)
        self.station, self.late = station, late or {}

    def validate_plan(self, plan):
        res = super().validate_plan(plan)
        stays = [t for t in res.timeline if t.kind == "STAY"]
        line, at, here = [], START, ("terminal:역", self.station)
        for t in stays:
            x = self.xs[t.place_id]
            end = at + timedelta(minutes=abs(x - here[1]) * 10)
            line.append(TimelineItem(kind="MOVE", from_id=here[0], to_id=t.place_id, mode="bus",
                                     start_at=at, end_at=end, is_estimate=True))
            start = max(end, self.late.get(t.place_id, end))
            at = start + (t.end_at - t.start_at)
            line.append(TimelineItem(kind="STAY", place_id=t.place_id, start_at=start, end_at=at,
                                     is_estimate=False))
            here = (t.place_id, x)
        line.append(TimelineItem(kind="MOVE", from_id=here[0], to_id="terminal:역", mode="bus", start_at=at,
                                 end_at=at + timedelta(minutes=abs(here[1] - self.station) * 10),
                                 is_estimate=True))
        return res.model_copy(update={"timeline": line})


def test_way_from_and_to_the_station_counts():
    # 역은 0. B-C-A는 장소끼리만 보면 더 길지만(8칸), 역까지 치면 한 바퀴 도는 쪽이 덜 걷는다
    spec = [("A", 1, HIST), ("B", 5, ART), ("C", 6, NATURE)]
    cands, xs = {p: cand(p, x, c) for p, x, c in spec}, {p: x for p, x, _ in spec}
    p = plan_of("BAC")  # 역 5, 4, 5, 역 6 = 20칸
    tools = _FromStation(cands, xs, station=0)
    c = choose_order(p, tools.validate_plan(p), cands, tools.validate_plan)
    assert move_min(c) == 120  # 역 → 가까운 곳 → 먼 곳 → 역 12칸


def test_waiting_for_a_place_to_open_is_not_a_shorter_way():
    spec = [("A", 1, HIST), ("B", 2, ART), ("C", 3, NATURE)]
    cands, xs = {p: cand(p, x, c) for p, x, c in spec}, {p: x for p, x, _ in spec}
    late = {"A": START + timedelta(hours=3)}  # A부터 가면 이동은 짧아도 문 앞에서 세 시간 가까이 기다린다
    tools = _FromStation(cands, xs, station=0, late=late)
    p = plan_of("BAC")
    c = choose_order(p, tools.validate_plan(p), cands, tools.validate_plan)
    assert ids(c)[0] != "A"


def test_ride_between_regions_is_not_counted():
    cands, tools = setup(LINE)
    check = tools.validate_plan(plan_of("ABCD"))
    ride = TimelineItem(kind="MOVE", from_id="terminal:대전역", to_id="terminal:역", mode="무궁화호",
                        start_at=START - timedelta(hours=1), end_at=START, is_estimate=False)
    assert move_seconds(check.model_copy(update={"timeline": [ride, *check.timeline]})) == move_seconds(check)


def test_shorter_order_that_fails_validation_is_not_used():
    cands, tools = setup(LINE, fail=lambda o: "".join(o) != "ACBD")
    p = plan_of("ACBD")
    orig = tools.validate_plan(p)
    c = choose_order(p, orig, cands, tools.validate_plan)
    assert c.plan is p and c.check is orig and c.reorder is None


def test_original_fails_but_reordered_passes_survives():
    cands, tools = setup(LINE, fail=lambda o: "".join(o) == "ACBD")
    c = run("ACBD", cands, tools)
    assert c.check.passed and ids(c) != "ACBD"
    assert c.reorder["before_passed"] is False and c.reorder["before_move_min"] is None


def test_original_fails_and_nothing_passes_returns_original_failure():
    cands, tools = setup(LINE, fail=lambda o: True)
    p = plan_of("ACBD")
    orig = tools.validate_plan(p)
    c = choose_order(p, orig, cands, tools.validate_plan)
    assert c.plan is p and c.check is orig and not c.check.passed and c.reorder is None


def test_tie_keeps_original_order():
    # 같은 시간이면 원래 순서: 모든 칸이 같은 자리라 이동 시간이 늘 같은 가짜 도구
    cands, _ = setup(LINE)
    tools = _FlatTools(cands)
    p = plan_of("ACBD")
    orig = tools.validate_plan(p)
    c = choose_order(p, orig, cands, tools.validate_plan)
    assert c.plan is p and c.reorder is None


class _FlatTools(LineTools):
    def __init__(self, cands):
        super().__init__(cands, {p: 0 for p in cands})  # 모든 칸이 같아 이동 시간이 늘 같다


# ---- 지킬 조건

def test_night_place_stays_last():
    names = {"C": "금강 야경 산책"}
    spec = [("A", 0, HIST), ("B", 1, ART), ("C", 2, NATURE), ("D", 3, REST)]
    cands, tools = setup(spec, names)
    c = run("ABDC", cands, tools)  # 야경(C)이 마지막. D를 C 앞에 두는 게 원래
    assert ids(c)[-1] == "C"
    # 비교: 같은 좌표에서 야경이 아니면 C가 마지막이 아닌 더 빠른 순서(ABCD)로 간다
    cands2, tools2 = setup(spec)
    assert ids(run("ABDC", cands2, tools2)) == "ABCD"


def test_lunch_arrival_is_kept_in_lunch_window():
    # 시작 10:30, 머무름 90분. 원래 A→F→B→C: F는 12:15 도착(점심 시간대)
    spec = [("A", 0, HIST), ("F", 2, FOOD), ("B", 1, ART), ("C", 3, NATURE)]
    cands, tools = setup(spec)
    c = run("AFBC", cands, tools)
    arrive = {t.place_id: t.start_at for t in c.check.timeline if t.kind == "STAY"}
    assert c.reorder is not None
    assert "11:30" <= arrive["F"].astimezone(KST).strftime("%H:%M") <= "13:30"
    assert ids(c) != "ABFC"  # F가 14시에 도착하는 가장 빠른 순서는 못 쓴다
    # 비교: F가 맛집·카페가 아니면 ABFC로 간다
    spec2 = [("A", 0, HIST), ("F", 2, REST), ("B", 1, ART), ("C", 3, NATURE)]
    cands2, tools2 = setup(spec2)
    assert ids(run("AFBC", cands2, tools2)) == "ABFC"


def test_adjacent_same_category_is_not_created():
    spec = [("A", 0, HIST), ("B", 1, HIST), ("C", 2, ART), ("D", 3, NATURE)]
    cands, tools = setup(spec)
    p = plan_of("ACBD")  # A-B가 떨어져 있다 (연달아 같은 카테고리 없음)
    c = choose_order(p, tools.validate_plan(p), cands, tools.validate_plan)
    assert c.plan is p and c.reorder is None  # ABCD·DCBA는 A-B가 붙어서 못 쓴다
    # 비교: 카테고리가 다르면 바뀐다
    cands2, tools2 = setup(LINE)
    assert ids(run("ACBD", cands2, tools2)) == "ABCD"


def test_adjacent_same_category_already_in_original_is_not_a_constraint():
    spec = [("A", 0, HIST), ("B", 1, HIST), ("C", 2, ART), ("D", 3, NATURE)]
    cands, tools = setup(spec)
    c = run("ABDC", cands, tools)  # 원래부터 A-B 연달아
    assert ids(c) == "ABCD"


def test_last_place_must_not_match_kept_course():
    spec = [("D", 3, REST), ("B", 1, ART), ("C", 2, NATURE), ("A", 0, HIST)]
    cands, tools = setup(spec)
    assert ids(run("DBCA", cands, tools)) == "ABCD"  # 제한이 없으면 D로 끝나는 ABCD(30분)가 가장 빠르다
    c = run("DBCA", cands, tools, kept_last_ids=frozenset("D"))
    assert ids(c) == "DCBA"  # D로 끝나지 않는 짧은 순서 (45분 < 원래 60분)
    c2 = run("DBCA", cands, tools, kept_last_ids=frozenset("A"))  # 원래부터 같음: 마지막 장소는 그대로
    assert ids(c2)[-1] == "A"


def test_last_place_already_same_as_kept_course_stays_last():
    cands, tools = setup(LINE)
    c = run("ACBD", cands, tools, kept_last_ids=frozenset("D"))
    assert ids(c) == "ABCD"  # 마지막 D는 그대로, 나머지만 바뀜


# ---- 원래 순서로 가는 경우

def test_missing_coordinates_keep_original():
    cands, tools = setup(LINE)
    cands["C"] = cands["C"].model_copy(update={"lat": None, "lng": None})
    p = plan_of("ACBD")
    orig = tools.validate_plan(p)
    n = len(tools.calls)
    c = choose_order(p, orig, cands, tools.validate_plan)
    assert c.plan is p and c.check is orig and c.reorder is None
    assert len(tools.calls) == n  # 다른 순서를 검증해 보지도 않는다


def test_validation_error_on_alternative_keeps_original():
    cands, tools = setup(LINE)
    p = plan_of("ACBD")
    orig = tools.validate_plan(p)

    def boom(_plan):
        raise RuntimeError("검증기 오류")

    c = choose_order(p, orig, cands, boom)
    assert c.plan is p and c.check is orig and c.reorder is None


def test_unexpected_error_keeps_original():
    cands, tools = setup(LINE)
    p = plan_of("ACBD")
    orig = tools.validate_plan(p)
    c = choose_order(p, orig, {"A": None}, tools.validate_plan)  # type: ignore[dict-item]
    assert c.plan is p and c.reorder is None


def test_deadline_passed_keeps_original():
    cands, tools = setup(LINE)
    p = plan_of("ACBD")
    orig = tools.validate_plan(p)
    n = len(tools.calls)
    c = choose_order(p, orig, cands, tools.validate_plan, deadline=0.0)
    assert c.plan is p and c.reorder is None and len(tools.calls) == n


# ---- pipeline 연결

class GeoTools(FakeTools):
    """FakeTools + 이동 시간을 좌표 거리로 만든다 (직선거리 1km = 3분)."""

    def _result(self, plan, by_id, failures):
        from app.agent.route_order import _km

        res = super()._result(plan, by_id, failures)
        at = self.request.depart_after
        items, prev = [], None
        for stop in plan.stops:
            if prev is not None:
                end = at + timedelta(minutes=round(_km(by_id[prev], by_id[stop.place_id]) * 3))
                items.append(TimelineItem(kind="MOVE", from_id=prev, to_id=stop.place_id, mode="bus",
                                          start_at=at, end_at=end, is_estimate=True))
                at = end
            end = at + timedelta(minutes=stop.stay_min)
            items.append(
                TimelineItem(kind="STAY", place_id=stop.place_id, start_at=at, end_at=end, is_estimate=False)
            )
            at, prev = end, stop.place_id
        return res.model_copy(update={"timeline": items})


def _geo_pipeline(request, cands):
    t = GeoTools(request=request, candidates=cands)
    client = FakeLLMClient(responses=[answer(disjoint_plans(cands, "공주", 4))])
    return t, run_generation(request, t, client=client)


def test_pipeline_keeps_reordered_plan_and_logs_before_after(request_normal, region_candidates):
    t, run_ = _geo_pipeline(request_normal, region_candidates)
    assert run_.result.ok
    moved = [e for e in run_.log.trace if e.get("reorder")]
    assert moved  # 이 조건에서는 순서가 바뀐 코스가 있다 (아래 반복이 비지 않게)
    for e in moved:
        m = e["reorder"]
        assert m["before_passed"] and m["after_move_min"] < m["before_move_min"]
        assert [s["place_id"] for s in m["after"]] == [s["place_id"] for s in e["stops"]]
        assert sorted(s["place_id"] for s in m["before"]) == sorted(s["place_id"] for s in m["after"])
        assert "순서 바꿈" in render_trace([e])
    # 결과로 남은 코스의 검증 결과는 그 코스 순서의 것이다
    for plan, check in zip(run_.result.plans, run_.result.checks, strict=True):
        stays = [x.place_id for x in check.timeline if x.kind == "STAY"]
        assert stays == [s.place_id for s in plan.stops]
    assert all("reorder" not in e for e in run_.log.trace if e not in moved)


def test_pipeline_unchanged_when_no_shorter_order_passes(request_normal, region_candidates):
    # 순서를 바꾸면 안 되는 도구(항상 같은 이동 시간): 결과 순서가 LLM 순서와 같고 trace에 reorder가 없다
    t = FakeTools(request=request_normal, candidates=region_candidates)
    plans = disjoint_plans(region_candidates, "공주", 4)
    client = FakeLLMClient(responses=[answer(plans)])
    r = run_generation(request_normal, t, client=client)
    assert r.result.ok
    got = [[s.place_id for s in p.stops] for p in r.result.plans]
    assert got == [[s["place_id"] for s in p["stops"]] for p in plans]
    assert not any(e.get("reorder") for e in r.log.trace)
