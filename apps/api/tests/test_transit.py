"""이동 시간 (B6). 네트워크·실제 DB 없이 돈다: TMAP은 가짜 클라이언트·httpx.MockTransport, 캐시는 메모리.

B6 완료 확인: 같은 구간 두 번째 요청은 API 0회, 상한을 넘으면 0회, 실패하면 estimate.
"""

import json
import logging
import math
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from agent_io import GenerateRequest, PlanDraft, PlanStop

from app.clock import KST
from app.config import rules
from app.paths import REPO_ROOT
from app.repo import FakePlaceRepo
from app.repo.places import TransitRoute
from app.transit import (
    CachedLeg,
    MemoryTravelCache,
    TmapClient,
    TmapError,
    TravelService,
    build_travel_service,
    load_terminal_points,
    parse_routes,
    resolve_demo_legs,
    straight_m,
)
from app.transit.tmap import URL, TmapRoute
from app.validator import TravelUnavailable, load_validation_data, validate

FIX = REPO_ROOT / "apps" / "api" / "tests" / "fixtures"
TMAP_BODY = json.loads((FIX / "tmap_transit_routes.json").read_text(encoding="utf-8"))
NOW = datetime(2026, 12, 22, 10, 0, tzinfo=KST)
AT = datetime(2026, 12, 22, 11, 0, tzinfo=KST)

# 대전 원도심 (validator_places.json 좌표)
SUNG = (36.327685, 127.427338)  # 성심당 본점 근처
NEAR = (36.330, 127.430)  # 약 350m
FAR = (36.366868, 127.388459)  # 이응노미술관 근처, 약 5km


class FakeTmap:
    def __init__(self, result=None, error=None):
        self.calls = 0
        self.result = result or TmapRoute(mode="대중교통", minutes=18, distance_m=2100, fare=1500)
        self.error = error

    def route(self, a, b, depart_at):
        self.calls += 1
        if self.error:
            raise self.error
        return self.result


def service(**kw):
    base = dict(
        points={"a": SUNG, "b": NEAR, "c": FAR},
        rules=rules(),
        demo_legs={("a", "c")},
        clock=lambda: NOW,
    )
    base.update(kw)
    return TravelService(**base)


# ---------- 거리 추정 ----------


def test_walk_estimate_under_walk_max():
    leg = service()("a", "b", AT)
    est = rules()["estimate"]
    dist = straight_m(SUNG, NEAR) * est["detour_factor"]
    assert leg.mode == "도보" and leg.fare == 0
    assert leg.minutes == math.ceil(dist / est["walk_m_per_min"])
    assert leg.provider == "estimate" and leg.is_estimate
    assert leg.arrive_at == AT + timedelta(minutes=leg.minutes)


def test_bus_estimate_over_walk_max():
    r = rules()
    leg = service(demo_legs=set())("a", "c", AT)
    dist = straight_m(SUNG, FAR) * r["estimate"]["detour_factor"]
    assert leg.mode == "시내버스"
    assert leg.fare == r["estimate"]["city_bus_fare"]
    assert (
        leg.minutes == math.ceil(dist / 1000 / r["estimate"]["bus_km_per_h"] * 60) + r["transfer_buffer_min"]
        + r["estimate"]["bus_walk_min"]
    )
    assert leg.distance_m == round(dist)


def test_same_place_is_zero():
    leg = service()("a", "a", AT)
    assert leg.minutes == 0 and leg.arrive_at == AT


def test_place_without_coords_is_unavailable():
    with pytest.raises(TravelUnavailable):
        service()("a", "no-coords", AT)


def test_terminal_without_coords_uses_access_estimate():
    r = rules()
    leg = service()("terminal:부여시외버스터미널", "a", AT)
    assert leg.minutes == r["estimate"]["terminal_access_min"]
    assert leg.fare == r["estimate"]["city_bus_fare"] and leg.is_estimate


def test_terminal_with_manual_coords_uses_distance(tmp_path):
    csv = tmp_path / "t.csv"
    csv.write_text(
        "name,lat,lng,source\n부여시외버스터미널,36.2779,126.9105,https://example.org/official\n없는출처,1,2,\n",
        encoding="utf-8-sig",
    )
    pts = load_terminal_points(csv)
    assert pts == {"terminal:부여시외버스터미널": (36.2779, 126.9105)}  # 출처 없는 줄은 버림
    svc = service(points={"a": (36.2800, 126.9100), **pts})
    assert svc("terminal:부여시외버스터미널", "a", AT).mode == "도보"


def test_missing_terminal_file_is_empty(tmp_path):
    assert load_terminal_points(tmp_path / "none.csv") == {}


def test_repo_terminal_file_has_official_points():
    """data/terminals.csv(커밋됨): 지역 '가는 편' 도착 터미널 좌표. 공공데이터 출처·확인일이 있다."""
    import csv

    from app.transit.loader import TERMINALS_CSV

    pts = load_terminal_points()
    # 시각표에 있는 '가는 편' 도착지 모두. 빠지면 첫 장소 길 안내가 NO_ORIGIN이 된다
    seed = REPO_ROOT / "db" / "seed" / "transit_timetable.json"
    routes = json.loads(seed.read_text(encoding="utf-8"))
    names = {r["to_terminal"] for r in routes if r["direction"] == "가는 편"}
    assert len(names) >= 9
    assert {f"terminal:{n}" for n in names} <= set(pts)
    direct = json.loads((REPO_ROOT / "db" / "seed" / "direct_routes.json").read_text(encoding="utf-8"))
    assert {f"terminal:{r[k]}" for r in direct for k in ("from_terminal", "to_terminal")} <= set(pts)
    for lat, lng in pts.values():
        assert 34.7 < lat < 37.6 and 126 < lng < 129.1  # 여수~서울, 목포~부산, [위도, 경도]
    with TERMINALS_CSV.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            assert row["source"].startswith("https://") and row["checked_at"], row["name"]


# ---------- 시외 (seed) ----------


def route(**kw):
    base = dict(
        region="부여",
        direction="가는 편",
        mode="시외버스",
        from_terminal="대전서남부터미널",
        to_terminal="부여시외버스터미널",
        minutes=87,
        fare=9600,
        fare_is_estimate=False,
        first_departure=None,
        last_departure=None,
        last_departure_next_day=False,
    )
    base.update(kw)
    return TransitRoute(**base)


def test_terminal_to_terminal_reads_seed_only():
    tmap = FakeTmap()
    svc = service(routes=[route()], tmap=tmap, cache=MemoryTravelCache())
    leg = svc("terminal:대전서남부터미널", "terminal:부여시외버스터미널", AT)
    assert (leg.mode, leg.minutes, leg.fare) == ("시외버스", 87, 9600)
    assert tmap.calls == 0


def test_terminal_route_without_minutes_is_unavailable():
    svc = service(routes=[route(minutes=None)])
    with pytest.raises(TravelUnavailable):
        svc("terminal:대전서남부터미널", "terminal:부여시외버스터미널", AT)


# ---------- TMAP: 캐시·상한·실패 ----------


def test_second_request_uses_cache_not_api():
    tmap, cache = FakeTmap(), MemoryTravelCache()
    svc = service(tmap=tmap, cache=cache)
    first = svc("a", "c", AT)
    second = svc("a", "c", AT + timedelta(hours=2))
    assert tmap.calls == 1  # 두 번째는 API 0회
    assert first.provider == second.provider == "tmap" and not second.is_estimate
    assert second.minutes == 18 and second.depart_at == AT + timedelta(hours=2)
    row = next(iter(cache.rows.values()))
    assert row.expires_at - row.fetched_at < timedelta(hours=24)


def test_non_demo_leg_never_calls_tmap():
    tmap = FakeTmap()
    leg = service(tmap=tmap, cache=MemoryTravelCache())("a", "b", AT)
    assert tmap.calls == 0 and leg.provider == "estimate"


def test_daily_cap_reached_calls_zero_times():
    cap = rules()["tmap_daily_cap"]
    old = [
        CachedLeg(
            "tmap",
            f"x{i}",
            f"y{i}",
            "대중교통",
            10,
            1500,
            1000,
            NOW - timedelta(minutes=i + 1),
            NOW + timedelta(hours=20),
        )
        for i in range(cap)
    ]
    tmap = FakeTmap()
    leg = service(tmap=tmap, cache=MemoryTravelCache(old))("a", "c", AT)
    assert tmap.calls == 0 and leg.provider == "estimate"


def test_yesterdays_calls_do_not_count():
    cap = rules()["tmap_daily_cap"]
    yday = NOW - timedelta(days=1)
    old = [
        CachedLeg("tmap", f"x{i}", f"y{i}", "대중교통", 10, 1500, 1000, yday, yday + timedelta(hours=1))
        for i in range(cap)
    ]
    tmap = FakeTmap()
    assert service(tmap=tmap, cache=MemoryTravelCache(old))("a", "c", AT).provider == "tmap"
    assert tmap.calls == 1


def test_failure_falls_back_to_estimate_and_counts():
    tmap, cache = FakeTmap(error=TmapError("HTTP 500")), MemoryTravelCache()
    svc = service(tmap=tmap, cache=cache, rules={**rules(), "tmap_daily_cap": 1})
    leg = svc("a", "c", AT)
    assert leg.provider == "estimate" and leg.is_estimate and tmap.calls == 1
    svc("a", "c", AT)  # 실패 1건도 상한에 들어가서 다시 부르지 않는다
    assert tmap.calls == 1 and cache.rows == {}


def test_expired_cache_is_not_used():
    old = CachedLeg(
        "tmap", "a", "c", "대중교통", 99, 1500, 1000, NOW - timedelta(hours=30), NOW - timedelta(hours=7)
    )
    tmap = FakeTmap()
    leg = service(tmap=tmap, cache=MemoryTravelCache([old]))("a", "c", AT)
    assert tmap.calls == 1 and leg.minutes == 18


def test_team_measured_value_wins_and_needs_no_key():
    team = CachedLeg("team", "a", "c", "대중교통", 25, 1500, 4000, NOW - timedelta(days=3), None)
    leg = service(cache=MemoryTravelCache([team]))("a", "c", AT)
    assert leg.minutes == 25 and not leg.is_estimate


def test_no_key_means_estimate():
    leg = service(tmap=None, cache=MemoryTravelCache())("a", "c", AT)
    assert leg.provider == "estimate"


def test_warns_past_80_percent(caplog):
    r = rules()
    cap = r["tmap_daily_cap"]
    before = math.ceil(cap * r["tmap_warn_ratio"]) - 1
    old = [
        CachedLeg(
            "tmap",
            f"x{i}",
            f"y{i}",
            "대중교통",
            10,
            1500,
            1000,
            NOW - timedelta(minutes=5),
            NOW + timedelta(hours=20),
        )
        for i in range(before)
    ]
    with caplog.at_level(logging.WARNING, logger="app.transit.service"):
        service(tmap=FakeTmap(), cache=MemoryTravelCache(old))("a", "c", AT)
    assert any("한도" in m for m in caplog.messages)


# ---------- TMAP 응답 해석·HTTP ----------


def test_parse_picks_fastest_itinerary():
    r = parse_routes(TMAP_BODY)
    assert r == TmapRoute(mode="대중교통", minutes=math.ceil(1229 / 60), distance_m=9800, fare=1400)


def test_parse_walk_only():
    body = {
        "metaData": {
            "plan": {"itineraries": [{"totalTime": 600, "totalDistance": 700, "legs": [{"mode": "WALK"}]}]}
        }
    }
    assert parse_routes(body) == TmapRoute(mode="도보", minutes=10, distance_m=700, fare=0)


@pytest.mark.parametrize(
    "body",
    [
        {"result": {"status": 11, "message": "출발지와 도착지가 너무 가까움"}},
        {"metaData": {"plan": {"itineraries": []}}},
        {"unexpected": True},
    ],
)
def test_parse_errors(body):
    with pytest.raises(TmapError):
        parse_routes(body)


def mock_client(handler):
    return TmapClient("test-key", http=httpx.Client(transport=httpx.MockTransport(handler)))


def test_client_request_shape_and_kst_time():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("appKey")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=TMAP_BODY)

    utc = datetime(2026, 12, 22, 2, 30, tzinfo=timezone.utc)  # = KST 11:30
    r = mock_client(handler).route((36.3, 127.4), (36.4, 127.5), utc)
    assert seen["url"] == URL and seen["key"] == "test-key"
    assert seen["body"]["startX"] == "127.4" and seen["body"]["startY"] == "36.3"
    assert seen["body"]["searchDttm"] == "202612221130"
    assert r.minutes == 21


@pytest.mark.parametrize("status", [401, 429, 500])
def test_client_http_errors(status):
    with pytest.raises(TmapError) as e:
        mock_client(lambda req: httpx.Response(status, json={"error": {"code": "X"}})).route(
            (1, 2), (3, 4), AT
        )
    assert "test-key" not in str(e.value)


def test_client_network_error():
    def boom(request):
        raise httpx.ConnectError("down")

    with pytest.raises(TmapError):
        mock_client(boom).route((1, 2), (3, 4), AT)


def test_client_needs_key():
    with pytest.raises(ValueError):
        TmapClient("")


# ---------- 로더·검증 엔진과 같이 ----------


@pytest.fixture(scope="module")
def repo():
    return FakePlaceRepo.from_json(FIX / "validator_places.json")


def test_demo_legs_resolve_to_place_ids(repo):
    places = repo.places(verified_only=False)
    ids = {p.name: p.id for p in places}
    legs = resolve_demo_legs(places)  # 실제 config/demo_legs.json
    assert (ids["소제동 철도관사촌(솔랑시울길)"], ids["성심당 본점"]) in legs
    cfg = {"legs": [{"region": "대전", "from": "없는 곳", "to": "성심당 본점"}]}
    assert resolve_demo_legs(places, cfg) == set()


def test_build_without_env_is_estimate_only(repo):
    svc = build_travel_service(repo, use_env=False)
    assert svc.tmap is None and svc.cache is None
    assert len(svc.points) >= 16 and svc.routes


def test_validator_with_real_travel_service(repo):
    """B5 검증 엔진에 B6 get_travel을 끼워 대전 원도심 코스를 월요일로 → 통과."""
    places = {p.name: p for p in repo.places(verified_only=False)}
    stops = ["대전근현대사전시관", "성심당 본점", "소제동 철도관사촌"]
    plan = PlanDraft(
        region="대전",
        title="원도심",
        stops=[
            PlanStop(place_id=next(p.id for n, p in places.items() if n.startswith(s)), stay_min=60)
            for s in stops
        ],
    )
    d = datetime(2026, 12, 28, tzinfo=KST)  # 월요일
    request = GenerateRequest(
        male_count=1,
        female_count=1,
        budget_per_person=30000,
        trip_date=d.date(),
        depart_after=d.replace(hour=10),
        return_by=d.replace(hour=20),
        intensity="NORMAL",
        reveal_mode="FULL",
    )
    svc = build_travel_service(repo, use_env=False)
    res = validate(plan, load_validation_data(repo, request, "대전", svc))
    moves = [t for t in res.timeline if t.kind == "MOVE"]
    assert moves and all(t.is_estimate for t in moves)
    # 소제동은 운영시간이 비어 HOURS 실패가 날 수 있다 (B5 PR 메모). 이동(TRAVEL) 실패는 없어야 한다
    assert not [f for f in res.failures if f.rule == "TRAVEL"]
