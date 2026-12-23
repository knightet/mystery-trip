"""예매 안내: 카드 booking_recommended와 outbound_bus.booking_sites (config/booking.json)."""

import json
from urllib.parse import parse_qsl, urlsplit

from app import config
from app.paths import REPO_ROOT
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


def ride(mode, a, b, at="2026-12-24T09:12:00+09:00"):
    return {"mode": mode, "from_terminal": a, "to_terminal": b, "depart_at": at}


def test_booking_sites_from_config():
    cfg = config.load("booking.json")
    assert booking_sites(ride("시외버스", "대전복합터미널", "보령종합터미널"), 2, cfg) == [
        {"site_name": "티머니 시외버스 통합예매", "url": "https://txbus.t-money.co.kr/",
         "from_station": "대전복합", "to_station": "보령(대천)", "prefilled": False}]
    # 같은 두 터미널이라도 돌아오는 표는 창구에서만 파는 구간이 있다 (좌석 비지정 노선)
    assert booking_sites(ride("시외버스", "대전복합터미널", "공주종합버스터미널"), 2, cfg)
    assert booking_sites(ride("시외버스", "공주종합버스터미널", "대전복합터미널"), 2, cfg) == []
    assert booking_sites(ride("시외버스", "대전서남부터미널", "부여시외버스터미널"), 2, cfg) == []
    assert booking_sites(ride("KTX·열차", "대전복합터미널", "공주종합버스터미널"), 2, cfg) == []  # 수단
    assert needs_booking("시외버스", cfg) and needs_booking("KTX·열차", cfg)
    assert not needs_booking("BRT", cfg) and not needs_booking(None, cfg)


def test_sites_use_only_allowed_keys():
    cfg = {"booking_modes": ["시외버스"],
           "sites": [{"mode": "시외버스", "site_name": "x", "url": "https://x/",
                      "stations": {"A": "a", "B": "b"},
                      "source": "s", "checked_at": "2026-12-22"}]}
    # 출처 칸(source·checked_at)은 응답에 없음
    assert booking_sites(ride("시외버스", "A", "B"), 1, cfg) == [
        {"site_name": "x", "url": "https://x/", "from_station": "a", "to_station": "b", "prefilled": False}]
    assert booking_sites(ride("시외버스", "A", "C"), 1, cfg) == []


def test_train_link_opens_with_the_ride_filled_in(registry):  # noqa: F811
    out, = booking_sites(ride("KTX·열차", "서대전역", "정읍역"), 3)
    back, = booking_sites(ride("KTX·열차", "정읍역", "서대전역", "2026-12-24T18:40:00+09:00"), 3)
    assert out["prefilled"] and out["site_name"] == "코레일 승차권예매"
    url = urlsplit(out["url"])
    assert url.scheme == "https" and url.netloc == "www.korail.com" and out["url"].isascii()
    assert dict(parse_qsl(url.query)) == {
        "txtGoStart": "서대전", "txtGoEnd": "정읍", "txtGoAbrdDt": "20261224", "txtGoHour": "090000",
        "txtPsgFlg_1": "3"}
    assert dict(parse_qsl(urlsplit(back["url"]).query))["txtGoHour"] == "180000"
    assert component_validator(registry, "BookingSite").is_valid(out)


def test_every_train_station_in_the_timetable_can_be_booked():
    used = [r for f in ("transit_timetable.json", "direct_routes.json")
            for r in rows(json.loads((REPO_ROOT / "db" / "seed" / f).read_text("utf-8")))]
    trains = {(r["from_terminal"], r["to_terminal"]) for r in used if r["mode"] == "KTX·열차"}
    assert len(trains) > 20
    assert [t for t in trains if not booking_sites(ride("KTX·열차", *t))] == []


def rows(data):
    """시간표 파일 안에서 터미널이 있는 줄만."""
    if isinstance(data, dict):
        found = [data] if {"mode", "from_terminal", "to_terminal"} <= set(data) else []
        return found + [r for v in data.values() for r in rows(v)]
    return [r for v in data for r in rows(v)] if isinstance(data, list) else []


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
        assert bus["booking_sites"] == []  # 부여 버스는 좌석 비지정: 창구에서만 산다
        for r in card["outbound_rides"] + card["return_rides"]:
            assert r["booking_sites"] == []


def test_daejeon_card_needs_no_booking(client, repo):  # noqa: F811
    card = run_mode(client, repo, "FULL")["cards"][0]
    assert card["outbound_bus"] is None and card["booking_recommended"] is False
