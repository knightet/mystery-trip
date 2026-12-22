"""예매 안내: 카드 booking_recommended와 outbound_bus.booking_sites (config/booking.json)."""

from app import config
from app.services.cards import booking_sites, needs_booking
from tests.test_generate import (  # noqa: F401
    DAY,
    FakeExampleRepo,
    PlanResult,
    body,
    client,
    component_validator,
    example,
    plan,
    registry,
    repo,
    run_mode,
)


def test_booking_sites_from_config():
    cfg = config.load("booking.json")
    assert booking_sites("대전복합터미널", "시외버스", cfg) == [
        {"site_name": "티머니 시외버스 통합예매", "url": "https://txbus.t-money.co.kr/"}]
    assert [s["site_name"] for s in booking_sites("서대전역", "KTX·열차", cfg)] == ["코레일 승차권예매"]
    assert booking_sites("대전서남부터미널", "시외버스", cfg) == []  # 공식 예매처 확인 못 함 → 매표소 안내
    assert booking_sites("대전복합터미널", "KTX·열차", cfg) == []  # 수단이 다르면 없음
    assert needs_booking("시외버스", cfg) and needs_booking("KTX·열차", cfg)
    assert not needs_booking("BRT", cfg) and not needs_booking(None, cfg)


def test_sites_use_only_allowed_keys():
    cfg = {"booking_modes": ["시외버스"],
           "sites": [{"from_terminal": "A", "mode": "시외버스", "site_name": "x", "url": "https://x/",
                      "source": "s", "checked_at": "2026-12-22"}]}
    # 출처 칸(source·checked_at)은 응답에 없음
    assert booking_sites("A", "시외버스", cfg) == [{"site_name": "x", "url": "https://x/"}]


def test_buyeo_card_recommends_booking(client, repo, monkeypatch, registry):  # noqa: F811
    monkeypatch.setenv("DEMO_REGION", "부여")
    p = plan(repo, "부여", "사비 박물관과 연못", "국립부여박물관", "구드래돌쌈밥", "궁남지")
    client.deps.pipeline = lambda req, tools: PlanResult(ok=True, plans=[p], attempts=1)
    client.deps.examples = FakeExampleRepo([
        example("EX-B1", plan(repo, "부여", "예시 1", "궁남지", "구드래돌쌈밥", "부여 왕릉원")),
        example("EX-B2", plan(repo, "부여", "예시 2", "국립부여박물관", "구드래돌쌈밥", "부여 왕릉원")),
    ])
    r = client.post("/api/v1/courses/generate", json=body(start="08:30", end="21:00"))
    assert r.status_code == 200, r.text
    assert component_validator(registry, "GenerateResponse").is_valid(r.json())
    for card in r.json()["cards"]:
        bus = card["outbound_bus"]
        assert bus["mode"] == "시외버스" and bus["from_terminal"] == "대전서남부터미널"
        assert card["booking_recommended"] is True
        assert bus["booking_sites"] == []  # 서남부터미널 예매처는 아직 확인 못 함


def test_daejeon_card_needs_no_booking(client, repo):  # noqa: F811
    card = run_mode(client, repo, "FULL")["cards"][0]
    assert card["outbound_bus"] is None and card["booking_recommended"] is False
