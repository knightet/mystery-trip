"""B7 코스 만들기: build_tools, 재조합, 예시 코스 대체, DEMO_REGION, 숨김, 오류 모양. 네트워크·DB 없음.

데이터: tests/fixtures/validator_places.json (12/21 DB에서 뽑은 17곳). 날짜는 2026-12-22(화).
"""

import time
from dataclasses import replace
from datetime import date, datetime, timedelta
from datetime import time as clock

import pytest
import yaml
from agent_io import GenerateRequest, PlanDraft, PlanResult, PlanStop, TravelLeg
from fastapi.testclient import TestClient
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from app.clock import KST
from app.main import app
from app.paths import REPO_ROOT
from app.repo import FakePlaceRepo
from app.repo.examples import ExampleCourse, FakeExampleRepo
from app.repo.places import Departure
from app.routes import get_generate_deps
from app.services import build_tools
from app.services.generate import GenerateDeps, MemoryGenerationStore
from app.services.stub_planner import stub_generate_courses
from tests.test_contracts import CONTRACTS, OPENAPI_URI, component_validator, walk_dicts

FIX = REPO_ROOT / "apps" / "api" / "tests" / "fixtures" / "validator_places.json"
DAY = "2026-12-22"


@pytest.fixture(scope="module")
def repo():
    """fixture는 이용료 칸이 비어 있는 곳이 많다 (실제 DB는 무료 = 0). 여기서는 빈칸을 0으로 본다."""
    base = FakePlaceRepo.from_json(FIX)
    places = [replace(p, fee_adult=0) if p.fee_adult is None else p for p in base.places(verified_only=False)]
    # fixture에는 세종 오는 편이 없다 (실제 DB에는 있다). 없으면 도착 가능 판정이 세종을 뺀다
    back = [replace(r, direction="오는 편", from_terminal=r.to_terminal, to_terminal=r.from_terminal)
            for r in base.transit_routes("세종")]
    return FakePlaceRepo(places, base.holidays(), [*base.transit_routes(), *back])


@pytest.fixture(scope="module")
def registry():
    spec = yaml.safe_load((CONTRACTS / "openapi.yaml").read_text(encoding="utf-8"))
    res = Resource.from_contents(spec, default_specification=DRAFT202012)
    return Registry().with_resource(OPENAPI_URI, res)


def pid(repo, prefix):
    return next(p.id for p in repo.places(verified_only=False) if p.name.startswith(prefix))


def walk(from_id, to_id, at):
    return TravelLeg(from_id=from_id, to_id=to_id, mode="도보", minutes=15, distance_m=1000, fare=0,
                     depart_at=at, arrive_at=at + timedelta(minutes=15), provider="estimate",
                     is_estimate=True)


def example(code, p):
    stops = tuple({"seq": i, "place_id": s.place_id, "stay_min": s.stay_min}
                  for i, s in enumerate(p.stops, 1))
    return ExampleCourse(code, p.title, p.region, stops)


def body(mode="FULL", start="10:00", end="20:00", budget=30000, seed=1):
    return {"male_count": 1, "female_count": 1, "budget_per_person": budget, "trip_date": DAY,
            "depart_after": f"{DAY}T{start}:00+09:00", "return_by": f"{DAY}T{end}:00+09:00",
            "intensity": "RELAXED", "reveal_mode": mode, "seed": seed}


def plan(repo, region, title, *prefixes):
    stops = []
    for p in prefixes:
        place = next(x for x in repo.places(verified_only=False) if x.name.startswith(p))
        stops.append(PlanStop(place_id=place.id, stay_min=place.stay_min))
    return PlanDraft(region=region, title=title, stops=stops)


def good_plans(repo):
    return [
        plan(repo, "대전", "근대 건물과 숲", "이응노", "성심당", "상소동"),
        plan(repo, "대전", "숲길과 얼큰한 점심", "상소동", "대복식당", "보문산"),
        plan(repo, "대전", "원도심 한 바퀴", "대전근현대사", "성심당", "보문산"),
    ]


@pytest.fixture
def client(repo, monkeypatch):
    """의존성을 가짜로 바꿔 끼운 TestClient. deps.pipeline 등은 테스트에서 바꾼다."""
    monkeypatch.setenv("DEMO_REGION", "대전")
    deps = GenerateDeps(conn=repo, examples=FakeExampleRepo(), store=MemoryGenerationStore(),
                        pipeline=lambda req, tools: PlanResult(ok=False, plans=[], attempts=1),
                        pipeline_name="fake", travel=walk)
    app.dependency_overrides[get_generate_deps] = lambda: deps
    c = TestClient(app)
    c.deps = deps
    yield c
    app.dependency_overrides.clear()


# ---------------------------------------------------------------- build_tools
def test_build_tools_with_fake_db(repo):
    req = GenerateRequest.model_validate(body())
    tools = build_tools(repo, req, region="대전", travel=walk)
    names = {c.name for c in tools.list_candidates(req)}
    assert "성심당 본점" in names
    assert not any(n.startswith("소제동") for n in names)  # 화요일 운영시간 모름 → 후보 아님
    assert all(c.region == "대전" for c in tools.list_candidates(req))
    leg = tools.get_travel(pid(repo, "성심당"), pid(repo, "이응노"), datetime(2026, 12, 22, 10, tzinfo=KST))
    assert isinstance(leg, TravelLeg)
    assert tools.validate_plan(good_plans(repo)[0]).passed


def test_build_tools_uses_demo_region(repo, monkeypatch):
    monkeypatch.setenv("DEMO_REGION", "부여")
    tools = build_tools(repo, GenerateRequest.model_validate(body()), travel=walk)
    assert tools.region == "부여"
    assert {c.region for c in tools.list_candidates(tools.request)} == {"부여"}


def test_validate_plan_rejects_place_outside_candidates(repo):
    req = GenerateRequest.model_validate(body())
    tools = build_tools(repo, req, region="대전", travel=walk)
    bad = plan(repo, "대전", "x", "소제동", "성심당", "상소동")
    assert not tools.validate_plan(bad).passed


# ---------------------------------------------------------------- 생성 흐름
def test_fake_llm_fail_then_recombine_then_pass(client, repo, registry):
    good = good_plans(repo)
    calls = []

    def fake_llm(request, tools):  # 가짜 LLM: 1회째는 휴무 장소를 넣고, 실패 이유를 보고 바꾼다
        first = plan(repo, "대전", "근대 건물과 숲", "소제동", "성심당", "상소동")
        check = tools.validate_plan(first)
        calls.append(check.passed)
        assert not check.passed and check.failures[0].place_id == pid(repo, "소제동")
        checks = [tools.validate_plan(p) for p in good]
        calls.append(all(c.passed for c in checks))
        return PlanResult(ok=True, plans=good, checks=checks, attempts=2)

    client.deps.pipeline = fake_llm
    r = client.post("/api/v1/courses/generate", json=body())
    assert r.status_code == 200, r.text
    data = r.json()
    assert calls == [False, True]
    assert data["attempts"] == 2 and data["fallback"] is False
    assert [c["title"] for c in data["cards"]] == [p.title for p in good]
    first = [p["name"] for p in data["cards"][0]["places"]]
    assert first == ["이응노미술관", "성심당 본점", "상소동 산림욕장"]
    v = component_validator(registry, "GenerateResponse")
    assert v.is_valid(data), list(v.iter_errors(data))[:3]
    row = client.deps.store.rows[data["generation_id"]]
    assert row["region"] == "대전" and len(row["plans"]) == 3 and "error_code" not in row


def test_fallback_fills_with_example_courses(client, repo):
    good = good_plans(repo)
    client.deps.pipeline = lambda req, tools: PlanResult(ok=False, plans=good[:1], attempts=3)
    client.deps.examples = FakeExampleRepo([example(f"EX-{k}", g) for k, g in enumerate(good[1:])])
    r = client.post("/api/v1/courses/generate", json=body())
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["fallback"] is True and data["attempts"] == 3
    assert [c["title"] for c in data["cards"]] == [g.title for g in good]
    assert client.deps.store.rows[data["generation_id"]]["fallback"] is True


def titles(client):
    r = client.post("/api/v1/courses/generate", json=body())
    assert r.status_code == 200, r.text
    assert r.json()["fallback"] is True
    return [c["title"] for c in r.json()["cards"]]


@pytest.mark.parametrize("ai", ["short", "timeout"])
def test_filled_course_does_not_share_most_places(client, repo, ai):
    """준비된 코스 중 다른 코스와 절반 넘게 겹치는 것은 뒤로 미룬다."""
    good = good_plans(repo)
    twin = plan(repo, "대전", "거의 같은 코스", "이응노", "성심당", "보문산")
    ready = [twin, *good[1:]]
    if ai == "short":
        client.deps.pipeline = lambda req, tools: PlanResult(ok=False, plans=good[:1], attempts=3)
    else:
        client.deps.pipeline, client.deps.timeout_sec = slow, 0.05
        ready = [good[0], *ready]
    client.deps.examples = FakeExampleRepo([example(f"EX-{k}", g) for k, g in enumerate(ready)])
    assert titles(client) == [g.title for g in good]


def test_filled_courses_do_not_all_have_the_same_place(client, repo):
    """둘씩은 조금만 겹쳐도, 식당이 아닌 같은 장소가 셋 모두에 있는 코스는 뒤로 미룬다."""
    diner = next(p for p in repo.places() if p.name.startswith("대복식당"))
    client.deps.conn = more = FakePlaceRepo(
        [*repo.places(verified_only=False), replace(diner, id="diner-2", name="둘째 식당")],
        repo.holidays(), repo.transit_routes())
    good = good_plans(repo)
    again = plan(more, "대전", "또 산림욕장", "대전근현대사", "둘째 식당", "상소동")
    other = plan(more, "대전", "산림욕장 없이", "대전근현대사", "둘째 식당", "보문산")
    client.deps.pipeline = lambda req, tools: PlanResult(ok=False, plans=good[:2], attempts=3)
    client.deps.examples = FakeExampleRepo([example("EX-1", again), example("EX-2", other)])
    assert titles(client) == [good[0].title, good[1].title, "산림욕장 없이"]
    client.deps.examples = FakeExampleRepo([example("EX-1", again)])
    assert titles(client)[2] == "또 산림욕장"  # 그것밖에 없으면 오류 대신 쓴다


def test_same_food_place_in_all_three_is_fine(client, repo):
    good = [plan(repo, "대전", t, a, "성심당", b) for t, a, b in
            (("가", "이응노", "상소동"), ("나", "대전근현대사", "보문산"))]
    twin = plan(repo, "대전", "다", "이응노", "성심당", "보문산")  # 두 코스와 2/3씩 겹친다
    food_only = plan(repo, "대전", "라", "소제동", "성심당")
    from app.services.generate import _too_alike

    food = {pid(repo, "성심당")}
    assert _too_alike(twin, good, food) and not _too_alike(food_only, good, food)
    assert _too_alike(food_only, good, set())  # 식당이 아니었다면 셋 모두에 있는 장소다


def test_example_course_closed_that_day_is_not_used(client, repo):
    bad = plan(repo, "대전", "소제동 코스", "소제동", "성심당", "상소동")
    client.deps.examples = FakeExampleRepo([example("EX-X", bad)])
    client.deps.pipeline = lambda req, tools: PlanResult(ok=False, plans=good_plans(repo)[:2], attempts=3)
    r = client.post("/api/v1/courses/generate", json=body())
    # 문 닫은 예시 코스 대신 규칙 조합기 코스로 채운다
    assert r.status_code == 200 and r.json()["fallback"] is False
    assert "소제동 코스" not in [c["title"] for c in r.json()["cards"]]
    row = client.deps.store.rows[r.json()["generation_id"]]
    assert all(c["passed"] for c in row["checks"])


def test_no_course_error_shape_and_record(client, registry):
    r = client.post("/api/v1/courses/generate", json=body(start="13:00", end="14:30"))  # 될 수 없는 일정
    assert r.status_code == 422
    err = r.json()
    assert err["code"] == "NO_COURSE" and err["message_ko"] and err["message_en"]
    assert component_validator(registry, "Error").is_valid(err)
    assert [row["error_code"] for row in client.deps.store.rows.values()] == ["NO_COURSE"]
    # generations.attempts·fallback은 not null — 실패 기록에도 값이 있어야 DB에 남는다
    for row in client.deps.store.rows.values():
        assert isinstance(row["attempts"], int) and row["attempts"] >= 1
        assert row["fallback"] is False


def test_pipeline_exception_falls_back(client, repo):
    good = good_plans(repo)

    def broken(request, tools):
        raise RuntimeError("LLM 오류")

    client.deps.pipeline = broken
    client.deps.examples = FakeExampleRepo([example(f"EX-{k}", g) for k, g in enumerate(good)])
    r = client.post("/api/v1/courses/generate", json=body())
    assert r.status_code == 200 and r.json()["fallback"] is True


def slow(request, tools):
    time.sleep(0.5)
    return PlanResult(ok=False, plans=[], attempts=1)


def test_timeout_is_filled_with_ready_courses(client, repo):
    """AI가 제때 답하지 못해도 오류 대신 검증을 통과한 코스를 준다."""
    good = good_plans(repo)
    client.deps.pipeline, client.deps.timeout_sec = slow, 0.05
    client.deps.examples = FakeExampleRepo([example(f"EX-{k}", g) for k, g in enumerate(good)])
    r = client.post("/api/v1/courses/generate", json=body())
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["fallback"] is True and [c["title"] for c in data["cards"]] == [g.title for g in good]
    row = client.deps.store.rows[data["generation_id"]]
    assert row["fallback"] is True and all(c["passed"] for c in row["checks"])


@pytest.mark.parametrize("reason", ["LLM_UNAVAILABLE", "TIMEOUT", "NO_PASS"])
def test_silent_ai_is_filled_with_ready_courses(client, monkeypatch, reason):
    """AI가 답하지 않거나 통과하는 코스를 못 만들어도, 바꿔 볼 지역이 없으면 준비된 코스를 준다 (12/23)."""
    import sys
    import types
    from types import SimpleNamespace

    fake = types.ModuleType("fake_silent_pipeline")

    def generate_courses(request, tools):
        raise AssertionError("run_generation이 있으면 이건 부르지 않는다")

    def run_generation(request, tools, *, deadline_sec=None):
        glog = SimpleNamespace(reason=reason, reason_ko="", llm_calls=1, replan_notes=[])
        return SimpleNamespace(result=PlanResult(ok=False, plans=[], attempts=1), log=glog)

    generate_courses.__module__ = fake.__name__
    fake.generate_courses, fake.run_generation = generate_courses, run_generation
    monkeypatch.setitem(sys.modules, fake.__name__, fake)
    client.deps.pipeline, client.deps.pipeline_name = generate_courses, "agent"
    r = client.post("/api/v1/courses/generate", json=body())
    assert r.status_code == 200, r.text  # 조건에 맞춘 코스라 '예시 코스' 안내는 없다. 기록에는 남는다
    assert r.json()["fallback"] is False
    assert client.deps.store.rows[r.json()["generation_id"]]["fallback"] is True


def test_ai_gets_the_real_ride_times(client, repo, monkeypatch):
    """시각표가 있으면 AI에는 실제 차 시각을 주고, 검증은 고른 시각으로 한다."""
    monkeypatch.setenv("DEMO_REGION", "부여")
    seats = {"가는 편": (Departure(clock(8, 55), 90), Departure(clock(10, 0), 90)),
             "오는 편": (Departure(clock(16, 30), 90), Departure(clock(17, 30), 95))}
    routes = [replace(r, departures=seats[r.direction]) if r.region == "부여" else r
              for r in client.deps.conn.transit_routes()]
    timed = FakePlaceRepo(repo.places(verified_only=False), repo.holidays(), routes)
    monkeypatch.setattr(client.deps, "conn", timed)
    # 테스트 데이터는 부여 장소가 적어 코스가 3개가 안 된다. 여기서는 AI에 주는 조건만 본다
    monkeypatch.setattr("app.services.generate._look_harder", lambda *a: None)
    seen = {}

    def spy(request, tools):
        seen.update(start=request.depart_after, end=request.return_by, pool=tools.list_candidates(request),
                    checked=(tools.data.request.depart_after, tools.data.request.return_by))
        return PlanResult(ok=False, plans=[], attempts=1)

    client.deps.pipeline = spy
    client.post("/api/v1/courses/generate", json=body(start="09:30", end="19:00"))
    assert f"{seen['start']:%H:%M}~{seen['end']:%H:%M}" == "10:00~18:00"  # 17:30 차는 19:05에 닿아 늦다
    assert f"{seen['checked'][0]:%H:%M}~{seen['checked'][1]:%H:%M}" == "09:30~19:00"
    assert seen["pool"]


def test_timeout_with_nothing_ready_asks_to_change_conditions(client, registry, monkeypatch):
    """준비된 코스까지 다 찾아본 뒤라 다시 눌러도 같다. '잠시 뒤 다시'가 아니라 조건을 바꾸라고 한다."""
    monkeypatch.setattr("app.services.stub_planner.stub_generate_courses",
                        lambda request, tools: PlanResult(ok=False, plans=[], attempts=1))
    monkeypatch.setattr("app.services.stub_planner.wide_courses", lambda request, tools, need: [])
    client.deps.pipeline = slow
    client.deps.timeout_sec = 0.05
    r = client.post("/api/v1/courses/generate", json=body())
    assert (r.status_code, r.json()["code"]) == (422, "NO_COURSE")
    assert "시간" in r.json()["message_ko"] and "바꿔" in r.json()["message_ko"]
    assert component_validator(registry, "Error").is_valid(r.json())


def test_bad_request_uses_error_shape(client):
    r = client.post("/api/v1/courses/generate", json=body(start="18:00", end="10:00"))
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"
    r = client.post("/api/v1/courses/generate", json={**body(), "region": "대전"})  # 지역은 받지 않는다
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"


# ---------------------------------------------------------------- 숨김 (serialize_card)
def run_mode(client, repo, mode, plans=None):
    good = plans or good_plans(repo)
    client.deps.pipeline = lambda req, tools: PlanResult(ok=True, plans=good, attempts=1)
    r = client.post("/api/v1/courses/generate", json=body(mode=mode))
    assert r.status_code == 200, r.text
    return r.json()


def test_random_cards_have_no_place_keys(client, repo, registry):
    data = run_mode(client, repo, "RANDOM")
    names = {p.name for p in repo.places(verified_only=False)}
    for card in data["cards"]:
        assert "places" not in card and "category_sequence" not in card
        for d in walk_dicts(card):
            assert not ({"name", "lat", "lng", "alight_stop"} & d.keys())
        assert not any(n in str(card) for n in names)
    assert component_validator(registry, "GenerateResponse").is_valid(data)


def test_partial_cards_show_categories_only(client, repo, registry):
    data = run_mode(client, repo, "PARTIAL")
    assert data["cards"][0]["category_sequence"] == ["전시·예술", "맛집·카페", "자연·풍경"]
    for card in data["cards"]:
        assert "places" not in card
        assert all("name" not in d for d in walk_dicts(card))
    assert component_validator(registry, "GenerateResponse").is_valid(data)


def test_title_with_place_name_is_hidden_in_partial(client, repo):
    good = good_plans(repo)
    good[0] = good[0].model_copy(update={"title": "성심당 빵 코스"})
    data = run_mode(client, repo, "PARTIAL", good)
    assert data["cards"][0]["title"] == "대전 미스터리 코스 1"
    full = run_mode(client, repo, "FULL", good)
    assert full["cards"][0]["title"] == "성심당 빵 코스"


def test_outbound_bus_and_return_time_for_buyeo(client, repo, monkeypatch, registry):
    monkeypatch.setenv("DEMO_REGION", "부여")
    p = plan(repo, "부여", "사비 박물관과 연못", "국립부여박물관", "구드래돌쌈밥", "궁남지")
    client.deps.pipeline = lambda req, tools: PlanResult(ok=True, plans=[p], attempts=1)
    client.deps.examples = FakeExampleRepo([
        example("EX-B1", plan(repo, "부여", "예시 1", "궁남지", "구드래돌쌈밥", "부여 왕릉원")),
        example("EX-B2", plan(repo, "부여", "예시 2", "국립부여박물관", "구드래돌쌈밥", "부여 왕릉원")),
    ])
    r = client.post("/api/v1/courses/generate", json=body(start="08:30", end="21:00"))
    assert r.status_code == 200, r.text
    card = r.json()["cards"][0]
    route_out = next(t for t in repo.transit_routes("부여") if t.direction == "가는 편")
    assert card["depart_terminal"] == route_out.from_terminal
    assert card["outbound_bus"]["fare"] == route_out.fare
    assert card["outbound_bus"]["depart_at"].startswith(DAY) and card["outbound_bus"]["mode"]
    assert card["return_time"] is not None
    assert card["cost"]["total"] == card["cost"]["transit"] + card["cost"]["admission"]
    assert component_validator(registry, "GenerateResponse").is_valid(r.json())


def test_daejeon_card_has_no_intercity_bus(client, repo):
    card = run_mode(client, repo, "FULL")["cards"][0]
    assert card["outbound_bus"] is None and card["return_time"] is None
    assert card["depart_terminal"] == "대전 시내"


# ---------------------------------------------------------------- 임시 조합기
def test_stub_planner_makes_three_passing_plans(repo):
    req = GenerateRequest.model_validate(body())
    tools = build_tools(repo, req, region="대전", travel=walk)
    result = stub_generate_courses(req, tools)
    assert result.ok and len(result.plans) == 3
    assert all(c.passed for c in result.checks)
    assert len({frozenset(s.place_id for s in p.stops) for p in result.plans}) == 3


def test_request_date_must_match(client):
    b = body()
    b["trip_date"] = str(date(2026, 12, 23))
    r = client.post("/api/v1/courses/generate", json=b)
    assert r.status_code == 422 and r.json()["code"] == "VALIDATION_ERROR"


# ---------------------------------------------------------------- 파이프라인 고르기 (안전장치)
def test_without_llm_settings_uses_stub_even_if_agent_exists(monkeypatch):
    from app.services import generate as gen

    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.setenv("LLM_MODEL", "some-model")
    assert gen.load_pipeline()[1] == "stub"
    monkeypatch.setenv("LLM_API_KEY", "x")
    monkeypatch.setenv("LLM_MODEL", "fake")
    assert gen.load_pipeline()[1] == "stub"


def test_with_llm_settings_tries_agent_pipeline(monkeypatch):
    import sys
    import types

    from app.services import generate as gen

    monkeypatch.setenv("LLM_API_KEY", "x")
    monkeypatch.setenv("LLM_MODEL", "some-model")
    fake = types.ModuleType("app.agent.pipeline")
    fake.generate_courses = lambda request, tools: None
    monkeypatch.setitem(sys.modules, "app.agent.pipeline", fake)
    assert gen.load_pipeline() == (fake.generate_courses, "agent")


def test_agent_pipeline_is_called_through_run_generation(client, repo, monkeypatch):
    """AI 파이프라인은 같은 모듈의 run_generation으로 부른다 (남은 시간 넘기기, 기록 남기기)."""
    import sys
    import types
    from types import SimpleNamespace

    good = good_plans(repo)
    seen = {}
    fake = types.ModuleType("fake_agent_pipeline")

    def generate_courses(request, tools):
        raise AssertionError("run_generation이 있으면 이건 부르지 않는다")

    def run_generation(request, tools, *, deadline_sec=None):
        seen["deadline_sec"] = deadline_sec
        checks = [tools.validate_plan(p) for p in good]
        glog = SimpleNamespace(model="m-1", prompt_version="course_planner_system.v2", seed=777,
                               reason=None, reason_ko=None, llm_calls=2, replan_notes=["휴관으로 교체"])
        return SimpleNamespace(result=PlanResult(ok=True, plans=good, checks=checks, attempts=2), log=glog)

    generate_courses.__module__ = fake.__name__
    fake.generate_courses, fake.run_generation = generate_courses, run_generation
    monkeypatch.setitem(sys.modules, fake.__name__, fake)
    client.deps.pipeline, client.deps.pipeline_name, client.deps.timeout_sec = generate_courses, "agent", 30
    r = client.post("/api/v1/courses/generate", json=body())
    assert r.status_code == 200, r.text
    assert 0 < seen["deadline_sec"] <= 30
    row = client.deps.store.rows[r.json()["generation_id"]]
    assert (row["model"], row["prompt_version"], row["seed"]) == ("m-1", "course_planner_system.v2", 777)
    assert row["attempts"] == 2


# ---------------------------------------------------------------- 다음 지역으로 다시
def test_region_without_three_courses_moves_to_next_region(client, repo, monkeypatch):
    """DEMO_REGION이 없으면 뽑힌 지역에서 3개가 안 나올 때 다른 지역을 이어서 해 본다."""
    from app import config
    from app.candidates import region_order
    from app.services.tools import snapshot

    monkeypatch.delenv("DEMO_REGION")
    # 모자 3개가 모두 같은 지역인 경우: 그 지역이 모자라면 묶음째 다른 지역으로 (2+1·모두 다름은 아래 테스트)
    monkeypatch.setattr("app.services.generate.card_regions",
                        lambda regions, seed, n: ("SAME", [regions[0]] * n))
    # fixture는 지역마다 장소가 10곳이 안 된다 → 장소가 있는 지역은 켜진 것으로 본다
    monkeypatch.setattr("app.candidates.region_ready", lambda places, rules: bool(places))
    snap = snapshot(repo)
    seed = next(s for s in range(100) if region_order(snap, s, config.rules())[0] != "대전")
    tried = []

    def only_daejeon(request, tools):
        tried.append(tools.region)
        plans = good_plans(repo) if tools.region == "대전" else []
        return PlanResult(ok=bool(plans), plans=plans, attempts=1)

    client.deps.pipeline = only_daejeon
    r = client.post("/api/v1/courses/generate", json=body(seed=seed))
    assert r.status_code == 200, r.text
    assert tried[0] != "대전" and tried[-1] == "대전"
    assert client.deps.store.rows[r.json()["generation_id"]]["region"] == "대전"


def test_demo_region_does_not_move_to_other_region(client, repo):
    tried = []

    def nothing(request, tools):
        tried.append(tools.region)
        return PlanResult(ok=False, plans=[], attempts=1)

    client.deps.pipeline = nothing
    r = client.post("/api/v1/courses/generate", json=body())
    assert r.status_code == 200 and {c["region"] for c in r.json()["cards"]} == {"대전"}  # 준비된 코스
    assert tried == ["대전"]


def test_stub_planner_orders_short_and_titles_without_names(repo):
    """12/21 실사용 점검: 동선이 지그재그였고 제목이 '미스터리 코스 1'이었다."""
    from app.services import stub_planner as sp

    req = GenerateRequest.model_validate(body())
    tools = build_tools(repo, req, region="대전", travel=walk)
    cands = {c.place_id: c for c in tools.list_candidates(req)}
    result = stub_generate_courses(req, tools)
    assert result.ok
    for plan in result.plans:
        stops = [cands[s.place_id] for s in plan.stops]
        assert sp.FOOD not in stops[0].categories  # 식사는 가운데쯤
        assert sp.FOOD not in stops[-1].categories
        assert "미스터리 코스" not in plan.title and plan.title.startswith("대전 ")
        assert not any(c.name.split("(")[0].strip() in plan.title for c in stops)
        shortest = sp.short_orders(stops, limit=sp.ORDERS_PER_PICK)  # 거리 짧은 순서 안에서
        assert [c.place_id for c in stops] in [[c.place_id for c in o] for o in shortest]


def test_short_orders_is_sorted_by_distance():
    from agent_io import Candidate

    from app.services import stub_planner as sp

    def c(name, lat, lng, cat="역사·유산"):
        return Candidate(place_id=name, name=name, region="대전", categories=[cat], hidden_level=1,
                         indoor=False, local_shop=False, stay_min=30, fee_adult=0, lat=lat, lng=lng,
                         open_windows=[], always_open=True, score=1.0)

    a, b, d = c("a", 36.30, 127.30), c("b", 36.30, 127.40), c("d", 36.30, 127.50)
    f = c("f", 36.30, 127.45, sp.FOOD)
    orders = sp.short_orders([d, a, f, b])
    assert [x.place_id for x in orders[0]] in (["a", "b", "f", "d"], ["d", "f", "b", "a"])
    assert [sp.path_km(o) for o in orders] == sorted(sp.path_km(o) for o in orders)
    assert sp.title_for("대전", 1, [a, f, b]) == "대전 역사·유산 탐방"


# ---------------------------------------------------------------- 모자 지역 섞기 (12/22 기본안 변경)
def _buyeo_plans(repo):
    return [plan(repo, "부여", "사비 박물관과 연못", "국립부여박물관", "구드래돌쌈밥", "궁남지")]


def _by_region(repo, tried=None):
    def pipeline(request, tools):
        if tried is not None:
            tried.append(tools.region)
        plans = {"대전": good_plans(repo), "부여": _buyeo_plans(repo)}.get(tools.region, [])
        return PlanResult(ok=bool(plans), plans=plans, attempts=1)
    return pipeline


def test_hats_can_have_different_regions(client, repo, monkeypatch, registry):
    """2개 같고 1개 다름: 모자 순서대로 지역이 놓이고, 지역마다 교통편이 맞고, 여행 지역도 그 모자 지역."""
    monkeypatch.setenv("DEMO_REGION", "대전,부여")
    monkeypatch.setattr("app.services.generate.card_regions",
                        lambda regions, seed, n: ("ONE_OFF", ["대전", "부여", "대전"]))
    tried = []
    client.deps.pipeline = _by_region(repo, tried)
    r = client.post("/api/v1/courses/generate", json=body(start="08:30", end="21:00"))
    assert r.status_code == 200, r.text
    cards = r.json()["cards"]
    assert [c["region"] for c in cards] == ["대전", "부여", "대전"]
    assert sorted(tried) == ["대전", "부여"]  # 지역마다 파이프라인 한 번
    assert cards[1]["outbound_bus"] is not None and cards[0]["outbound_bus"] is None
    assert len({c["title"] for c in cards}) == 3
    assert component_validator(registry, "GenerateResponse").is_valid(r.json())
    row = client.deps.store.rows[r.json()["generation_id"]]
    assert row["region"] == "대전,부여" and [p["region"] for p in row["plans"]] == ["대전", "부여", "대전"]

    from app.repo.trips import MemoryTripRepo
    from app.services.trips import TripDeps, create_trip

    trips = TripDeps(trips=MemoryTripRepo(client.deps.store), places=repo)
    made = create_trip(trips, r.json()["generation_id"], 1, "FULL")
    assert made["trip"]["region"] == "부여"


def test_short_region_group_moves_to_unused_region(client, repo, monkeypatch):
    """한 지역 묶음이 모자라면 그 묶음만 아직 안 쓴 지역으로 바꾼다 (모자 지역 경우가 유지된다)."""
    order = ["대전", "세종", "부여"]
    monkeypatch.setattr("app.services.generate.region_order", lambda snap, seed, rules: order)
    monkeypatch.setattr("app.services.generate.card_regions",
                        lambda regions, seed, n: ("ONE_OFF", ["대전", "세종", "대전"]))
    tried = []
    client.deps.pipeline = _by_region(repo, tried)
    r = client.post("/api/v1/courses/generate", json=body(start="08:30", end="21:00"))
    assert r.status_code == 200, r.text
    assert [c["region"] for c in r.json()["cards"]] == ["대전", "부여", "대전"]  # 세종 자리 → 부여
    assert sorted(tried[:2]) == ["대전", "세종"] and tried[2:] == ["부여"]  # 대전·세종 동시에, 그다음 부여

    monkeypatch.setattr("app.services.generate.card_regions",
                        lambda regions, seed, n: ("ALL_DIFF", ["세종", "대전", "부여"]))
    tried.clear()
    r = client.post("/api/v1/courses/generate", json=body(start="08:30", end="21:00"))
    # 세종을 바꿀 남은 지역이 없다 → 이미 채운 지역의 다른 코스로 채운다 (오류 화면 대신, 같은 코스는 아니다)
    assert r.status_code == 200, r.text
    assert [c["region"] for c in r.json()["cards"]][1:] == ["대전", "부여"]
    row = client.deps.store.rows[r.json()["generation_id"]]
    assert row["fallback"] is True
    assert len({frozenset(s["place_id"] for s in p["stops"]) for p in row["plans"]}) == 3
    assert all(c["passed"] for c in row["checks"])
    assert sorted(tried) == ["대전", "부여", "세종"]  # AI는 세 묶음을 동시에 한 번씩만 부른다


def test_region_groups_run_at_the_same_time(client, repo, monkeypatch):
    """모자 3개가 모두 다른 지역이면 지역마다 차례로가 아니라 동시에 부른다 (12/22 임소영 님 요청)."""
    monkeypatch.setenv("DEMO_REGION", "대전,부여")
    monkeypatch.setattr("app.services.generate.region_order", lambda snap, seed, rules: ["대전", "부여"])
    monkeypatch.setattr("app.services.generate.card_regions",
                        lambda regions, seed, n: ("ONE_OFF", ["대전", "부여", "대전"]))
    inner = _by_region(repo)

    def slow(request, tools):
        time.sleep(0.4)
        return inner(request, tools)

    client.deps.pipeline = slow
    t0 = time.monotonic()
    r = client.post("/api/v1/courses/generate", json=body(start="08:30", end="21:00"))
    took = time.monotonic() - t0
    assert r.status_code == 200, r.text
    assert [c["region"] for c in r.json()["cards"]] == ["대전", "부여", "대전"]
    assert took < 0.75  # 차례로면 0.8초 이상


def test_pipeline_gets_needed_plan_count(monkeypatch):
    """run_generation이 plan_count를 받으면 그 지역 묶음에 필요한 코스 수를 넘긴다."""
    import sys
    import types

    from app.services import generate as g

    seen = {}
    mod = types.ModuleType("fake_agent_pipeline")

    def run_generation(request, tools, *, deadline_sec=None, plan_count=3):
        seen["plan_count"] = plan_count
        return PlanResult(ok=False, plans=[], attempts=1)

    def generate_courses(request, tools):
        return PlanResult(ok=False, plans=[], attempts=1)

    generate_courses.__module__ = mod.__name__
    mod.run_generation = run_generation
    monkeypatch.setitem(sys.modules, mod.__name__, mod)
    deps = GenerateDeps(conn=None, examples=FakeExampleRepo([]), store=MemoryGenerationStore(),
                        pipeline=generate_courses, pipeline_name="agent")
    g._call_pipeline(deps, None, None, 1.0, need=1)
    assert seen["plan_count"] == 1

    def old_run(request, tools, *, deadline_sec=None):  # plan_count를 모르는 예전 꼴도 그대로 불린다
        seen["old"] = True
        return PlanResult(ok=False, plans=[], attempts=1)

    mod.run_generation = old_run
    g._call_pipeline(deps, None, None, 1.0, need=2)
    assert seen["old"]


# ---------------------------------------------------------------- 기다리는 시간 (12/23)
def test_ready_courses_go_to_the_pipeline(client, monkeypatch):
    """지역마다 찾아 둔 코스를 그 지역 파이프라인에 넘기고, 그것을 썼으면 generations.fallback에 남긴다."""
    import sys
    import types
    from types import SimpleNamespace

    seen = []
    mod = types.ModuleType("fake_agent_pipeline")

    def generate_courses(request, tools):
        raise AssertionError("run_generation이 있으면 이건 부르지 않는다")

    def run_generation(request, tools, *, deadline_sec=None, plan_count=3, ready=None):
        seen.append((tools.region, {p.region for p in ready}))
        plans = ready[:plan_count]
        glog = SimpleNamespace(trace=[{"kind": "ready", "passed": True}])
        return SimpleNamespace(log=glog, result=PlanResult(
            ok=True, plans=plans, checks=[tools.validate_plan(p) for p in plans], attempts=1))

    generate_courses.__module__ = mod.__name__
    mod.run_generation = run_generation
    monkeypatch.setitem(sys.modules, mod.__name__, mod)
    client.deps.pipeline, client.deps.pipeline_name = generate_courses, "agent"
    r = client.post("/api/v1/courses/generate", json=body(start="08:30", end="21:00"))
    assert r.status_code == 200, r.text
    assert seen and all(regions == {region} for region, regions in seen)
    row = client.deps.store.rows[r.json()["generation_id"]]
    assert row["fallback"] is True and r.json()["fallback"] is False  # 예시 코스 안내는 하지 않는다


def test_ai_is_not_waited_for_longer_than_the_rule(client, monkeypatch):
    """AI가 오래 걸리면 ai_wait_sec까지만 기다리고 규칙 조합기 코스를 준다."""
    from app import config

    real = config.rules()
    monkeypatch.setattr("app.services.generate.config.rules", lambda: {**real, "ai_wait_sec": 0.2})
    client.deps.pipeline = lambda request, tools: time.sleep(2)
    t0 = time.monotonic()
    r = client.post("/api/v1/courses/generate", json=body())
    assert r.status_code == 200, r.text
    assert time.monotonic() - t0 < 1.5
    row = client.deps.store.rows[r.json()["generation_id"]]
    assert row["fallback"] is True and all(c["passed"] for c in row["checks"])


def test_no_new_region_when_half_the_wait_is_gone(client, repo, monkeypatch):
    """남은 시간이 절반도 안 되면 다른 지역을 AI로 다시 하지 않고 찾아 둔 코스를 쓴다."""
    from app import config

    real = config.rules()
    monkeypatch.setattr("app.services.generate.config.rules", lambda: {**real, "ai_wait_sec": 1.0})
    monkeypatch.setenv("DEMO_REGION", "대전,부여")
    monkeypatch.setattr("app.services.generate.card_regions", lambda regions, seed, n: ("SAME", ["대전"] * n))
    tried = []

    def late(request, tools):
        tried.append(tools.region)
        time.sleep(0.6)
        return PlanResult(ok=False, plans=[], attempts=3)

    client.deps.pipeline = late
    r = client.post("/api/v1/courses/generate", json=body(start="08:30", end="21:00"))
    assert r.status_code == 200, r.text
    assert tried == ["대전"] and {c["region"] for c in r.json()["cards"]} == {"대전"}


def test_snapshot_cache_reads_the_db_once(repo, monkeypatch):
    """새것이면 그대로, 조금 지났으면 있는 것으로 답하고 뒤에서 읽기, 오래됐으면 읽고 답하기."""
    import threading

    from app.services import tools as t

    now, reads, done = [100.0], [], threading.Event()

    def read(source):
        reads.append(now[0])
        done.set()
        return FakePlaceRepo(source.places(verified_only=False))

    monkeypatch.setattr(t, "snapshot", read)
    cache = t.SnapshotCache(clock=lambda: now[0])
    first = cache.get(repo)
    assert cache.get(repo) is first and len(reads) == 1
    done.clear()
    now[0] += 301
    assert cache.get(repo) is first  # 기다리지 않는다
    assert done.wait(2)
    for _ in range(200):
        if cache.get(repo) is not first:
            break
        time.sleep(0.01)
    assert cache.get(repo) is not first and len(reads) == 2
    now[0] += 1801
    cache.get(repo)
    assert len(reads) == 3


def test_snapshot_cache_keeps_the_old_one_when_the_db_is_down(repo, monkeypatch):
    from app.services import tools as t

    now, calls = [0.0], []

    def read(source):
        calls.append(1)
        if len(calls) > 1:
            raise RuntimeError("DB 끊김")
        return FakePlaceRepo()

    monkeypatch.setattr(t, "snapshot", read)
    cache = t.SnapshotCache(clock=lambda: now[0])
    first = cache.get(repo)
    now[0] += 400
    assert cache.get(repo) is first
    for _ in range(200):
        if len(calls) == 2 and not cache._refreshing:
            break
        time.sleep(0.01)
    assert cache.get(repo) is first


def test_ai_still_has_time_to_write_the_titles(client, monkeypatch):
    """AI를 짧게 기다려도 파이프라인에는 카드 제목까지 쓸 마감을 준다 (12/23)."""
    import sys
    import types

    from app import config

    seen = {}
    fake = types.ModuleType("fake_titles_pipeline")

    def generate_courses(request, tools):
        raise AssertionError("run_generation이 있으면 이건 부르지 않는다")

    def run_generation(request, tools, *, deadline_sec=None):
        seen["deadline"] = deadline_sec
        return stub_generate_courses(request, tools)

    generate_courses.__module__ = fake.__name__
    fake.generate_courses, fake.run_generation = generate_courses, run_generation
    monkeypatch.setitem(sys.modules, fake.__name__, fake)
    client.deps.pipeline, client.deps.pipeline_name = generate_courses, "agent"
    assert client.post("/api/v1/courses/generate", json=body()).status_code == 200
    r = config.rules()
    # card_text.py: 남은 시간을 부를 수 있는 횟수로 나눠 copy_min_call_sec보다 적으면 만들지 않는다
    calls = (1 + r["copy_max_retries"]) * (1 + r["llm_transport_retries"])
    left = seen["deadline"] - r["ai_wait_sec"] - r["copy_deadline_margin_sec"]  # 늦게 골라도
    assert left / calls >= r["copy_min_call_sec"]


# ---------------------------------------------------------------- 짧은 일정: 막히면 다음 단계로 (12/23)
@pytest.mark.parametrize("intensity", ["RELAXED", "NORMAL", "HARD"])
@pytest.mark.parametrize("start,end", [("09:30", "14:00"), ("13:00", "18:00"), ("10:00", "17:00"),
                                       ("09:30", "19:00")])
def test_every_intensity_and_length_gets_three_courses(client, intensity, start, end):
    """어느 강도·시간이든 서로 다른 코스 3개가 나온다. AI가 아무것도 못 줘도 그렇다."""
    sent = {**body(start=start, end=end), "intensity": intensity}
    r = client.post("/api/v1/courses/generate", json=sent)
    assert r.status_code == 200, r.text
    row = client.deps.store.rows[r.json()["generation_id"]]
    assert all(c["passed"] for c in row["checks"])
    assert len({frozenset(s["place_id"] for s in p["stops"]) for p in row["plans"]}) == 3
    asked = {"RELAXED": 3, "NORMAL": 4, "HARD": 5}[intensity]
    for card, p in zip(r.json()["cards"], row["plans"], strict=True):
        assert (len(p["stops"]) < asked) == ("FEWER_STOPS" in card["risk_flags"])  # 줄였으면 알린다


def test_short_trip_does_not_wait_for_the_ai(client):
    """장소를 줄여야 되는 일정은 찾아 둔 코스를 바로 쓰고, 되는 코스가 없으면 바로 알린다."""
    def ai(request, tools):
        raise AssertionError("AI를 부르지 않는다")

    client.deps.pipeline = ai
    sent = {**body(start="13:00", end="18:00"), "intensity": "HARD"}
    r = client.post("/api/v1/courses/generate", json=sent)
    assert r.status_code == 200, r.text
    r = client.post("/api/v1/courses/generate", json=body(start="13:00", end="14:30"))
    assert (r.status_code, r.json()["code"]) == (422, "NO_COURSE")


def test_scarce_courses_do_not_wait_for_the_ai(client, monkeypatch):
    """평소 방법으로 1개만 나오는 일정은 넓게 찾아 채우고 AI를 부르지 않는다 (12/23: 20초 걸렸다)."""
    def one(request, tools):
        made = stub_generate_courses(request, tools)
        return PlanResult(ok=False, plans=made.plans[:1], attempts=1)

    def ai(request, tools):
        raise AssertionError("AI를 부르지 않는다")

    monkeypatch.setattr("app.services.stub_planner.stub_generate_courses", one)
    client.deps.pipeline = ai
    r = client.post("/api/v1/courses/generate", json=body())
    assert r.status_code == 200, r.text
    row = client.deps.store.rows[r.json()["generation_id"]]
    assert len({frozenset(s["place_id"] for s in p["stops"]) for p in row["plans"]}) == 3
    assert all(card["risk_flags"] == [] for card in r.json()["cards"])  # 고른 강도 그대로다


def test_wide_courses_keeps_the_rules(repo):
    """넓게 찾아도 식당 1곳, 머무는 시간은 강도 범위까지만 줄이고, 앞의 코스들은 절반 넘게 겹치지 않는다."""
    from app.services import stub_planner as sp

    req = GenerateRequest(**{**body(start="13:00", end="18:00")})
    tools = build_tools(repo, req, region="대전", travel=walk)
    by_id = {c.place_id: c for c in tools.list_candidates(req)}
    plans = sp.wide_courses(req, tools)
    assert len(plans) >= 3
    for p in plans:
        assert tools.validate_plan(p).passed
        stops = [by_id[s.place_id] for s in p.stops]
        assert sum(sp.FOOD in c.categories for c in stops) == 1
        assert all(s.stay_min == min(c.stay_min, 75) for s, c in zip(p.stops, stops, strict=True))
    tops = [{s.place_id for s in p.stops} for p in plans[:3]]
    assert all(len(a & b) <= 1 for i, a in enumerate(tops) for b in tops[i + 1:])
    assert [p.stops for p in sp.wide_courses(req, tools)] == [p.stops for p in plans]  # 같은 seed면 같다
