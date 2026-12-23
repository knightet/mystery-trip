"""예매 안내 계약: OutboundBus·Ride의 booking_sites와 config/booking.json (기획서 8장 '사전 예매 권장')."""

from tests.test_contracts import (  # noqa: F401
    CONFIG_DIR,
    EXAMPLES_DIR,
    component_validator,
    load_json,
    openapi,
    registry,
)

CARDS = ("generate_response_full.json", "generate_response_mixed.json", "generate_response_partial.json")

BUS = {"mode": "시외버스", "from_terminal": "대전복합터미널", "to_terminal": "공주종합버스터미널",
       "depart_at": "2026-12-28T10:00:00+09:00", "arrive_at": "2026-12-28T11:00:00+09:00", "fare": 6100}
SITE = {"site_name": "티머니 시외버스 통합예매", "url": "https://txbus.t-money.co.kr/"}


def test_outbound_bus_booking_sites(registry):  # noqa: F811
    v = component_validator(registry, "OutboundBus")
    assert v.is_valid(BUS)  # 선택 칸: 넣기 전 서버 응답과 호환
    assert v.is_valid({**BUS, "booking_sites": []})
    assert v.is_valid({**BUS, "booking_sites": [SITE]})
    assert not v.is_valid({**BUS, "booking_sites": [{**SITE, "url": "http://txbus.t-money.co.kr/"}]})
    assert not v.is_valid({**BUS, "booking_sites": [{"site_name": "x"}]})
    assert not v.is_valid({**BUS, "booking_sites": [{**SITE, "phone": "1688"}]})


def test_examples_recommend_booking_for_intercity_bus():
    for name in CARDS:
        for card in load_json(EXAMPLES_DIR / name)["cards"]:
            bus = card["outbound_bus"]
            assert card["booking_recommended"] is (bus is not None), name
            if bus:
                assert bus["booking_sites"], name


def test_booking_config_is_sourced():
    cfg = load_json(CONFIG_DIR / "booking.json")
    modes = set(cfg["booking_modes"])
    assert {"시외버스", "KTX·열차"} <= modes and "BRT" not in modes
    seen = set()
    for s in cfg["sites"]:
        assert s["mode"] in modes, s
        assert s["url"].startswith("https://") and s["site_name"], s
        assert s["source"] and s["checked_at"].startswith("2026-"), s  # 공식 페이지 확인 기록
        assert (s["mode"], s["url"]) not in seen, s
        seen.add((s["mode"], s["url"]))
        pairs = [tuple(p) for p in s.get("pairs", [])]
        assert len(pairs) == len(set(pairs)) and {x for p in pairs for x in p} <= set(s["stations"]), s


def test_ride_booking_sites(registry):  # noqa: F811
    v = component_validator(registry, "Ride")
    site = {**SITE, "from_station": "대전복합", "to_station": "공주", "prefilled": False}
    assert v.is_valid(BUS)  # 선택 칸
    assert v.is_valid({**BUS, "booking_sites": []}) and v.is_valid({**BUS, "booking_sites": [site]})
    assert not v.is_valid({**BUS, "booking_sites": [{**site, "url": "http://txbus.t-money.co.kr/"}]})
