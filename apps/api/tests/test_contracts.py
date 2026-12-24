"""계약(packages/contracts) 오프라인 검사: examples ↔ openapi.yaml, agent_io, config."""

import json
from pathlib import Path

import agent_io
import pytest
import yaml
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

REPO_ROOT = Path(__file__).resolve().parents[3]
CONTRACTS = REPO_ROOT / "packages" / "contracts"
EXAMPLES_DIR = CONTRACTS / "examples"
CONFIG_DIR = CONTRACTS / "config"
OPENAPI_URI = "urn:mystery-trip:openapi"

# examples 파일 → openapi.yaml 컴포넌트 이름
API_EXAMPLES = {
    "health_response.json": "HealthResponse",
    "regions_response.json": "RegionsResponse",
    "generate_request.json": "GenerateRequest",
    "generate_response_mixed.json": "GenerateResponse",
    "generate_response_full.json": "GenerateResponse",
    "generate_response_partial.json": "GenerateResponse",
    "generate_response_random.json": "GenerateResponse",
    "trip_create_request.json": "TripCreateRequest",
    "trip_create_response.json": "TripCreateResponse",
    "trip_public.json": "TripPublic",
    "trip_public_partial.json": "TripPublic",
    "arrive_request.json": "ArriveRequest",
    "arrive_response.json": "ArriveResponse",
    "mission_request.json": "MissionRequest",
    "mission_request_skip.json": "MissionRequest",
    "mission_response.json": "MissionResponse",
    "mission_response_skip.json": "MissionResponse",
    "trip_summary.json": "TripSummary",
    "step_route.json": "StepRoute",
    "step_route_none.json": "StepRoute",
    "step_route_request.json": "StepRouteRequest",
    "departure_route.json": "DepartureRoute",
    "departure_route_none.json": "DepartureRoute",
    "trip_public_rides.json": "TripPublic",
    "base_places.json": "BasePlacesResponse",
    "base_places_none.json": "BasePlacesResponse",
    "return_route.json": "ReturnRoute",
    "generate_request_places.json": "GenerateRequest",
    "error.json": "Error",
    "trip_chat_request.json": "TripChatRequest",
    "trip_chat_response_proposal.json": "TripChatResponse",
    "trip_chat_response_ask.json": "TripChatResponse",
}

# agent_io 예시 → pydantic 모델
AGENT_IO_EXAMPLES = {
    "agent_io_candidate.json": agent_io.Candidate,
    "agent_io_plan_draft.json": agent_io.PlanDraft,
    "agent_io_validation_result.json": agent_io.ValidationResult,
}

HIDDEN_PLACE_KEYS = {"name", "lat", "lng", "alight_stop"}

# docs/rules_defaults.md "키 이름" 표 (점 = 중첩 객체)
RULE_KEYS = [
    "return_buffer_min",
    "winter_months",
    "last_entry_default_min",
    "transfer_buffer_min",
    "estimate.walk_max_km",
    "estimate.detour_factor",
    "estimate.walk_m_per_min",
    "arrival_radius_m",
    "max_retries",
    "max_overlap_ratio",
    "meal_allow_unverified",
    "risky_headway_min",
    "tmap_daily_cap",
    "generate_timeout_sec",
    "ai_wait_sec",
    "places_fresh_sec",
    "places_keep_sec",
    "content_keep_sec",
    "photo_judge_timeout_sec",
    "tags_timeout_sec",
    "region_min_verified",
    "region_min_food",
    # #42 프롬프트 규칙 값 (A)
    "meal_count_min",
    "lunch_start",
    "lunch_end",
    "llm_transport_retries",
    "sunset_by_month",
    "sunset_default",
    # #109 카드 글·태그·사진 규칙 값 (A, 코드에 있던 기본값을 옮김)
    "title_max_chars",
    "summary_max_chars",
    "title_max_words",
    "summary_max_words",
    "copy_max_retries",
    "copy_deadline_margin_sec",
    "copy_min_call_sec",
    "tag_count",
    "tag_max",
    "tag_min",
    "tag_len_ko",
    "tag_len_en",
    "tags_regen_max",
    "tags_deadline_margin_sec",
    "tags_min_call_sec",
    "photo_deadline_margin_sec",
    "photo_min_call_sec",
    # 코스 고르기 LLM 호출 시간 (호출 하나가 멈춰도 다시 부를 수 있게)
    "course_call_timeout_sec",
    "course_deadline_margin_sec",
    "course_min_call_sec",
    # 대화로 일정 바꾸기 (12/23)
    "chat_message_max_chars",
    "chat_history_max_turns",
    "chat_timeout_sec",
    "chat_deadline_margin_sec",
    "chat_min_call_sec",
    "chat_max_per_trip",
    "chat_change_max_per_trip",
    "chat_candidates_try",
    "chat_proposal_ttl_min",
    "chat_tags_timeout_sec",
    "chat_echo_max_chars",
]

ENABLED_CATEGORIES = {"역사·유산", "전시·예술", "자연·풍경", "쉼·힐링", "액티비티", "맛집·카페"}


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def openapi() -> dict:
    return yaml.safe_load((CONTRACTS / "openapi.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def registry(openapi) -> Registry:
    resource = Resource.from_contents(openapi, default_specification=DRAFT202012)
    return Registry().with_resource(OPENAPI_URI, resource)


def component_validator(registry: Registry, name: str) -> Draft202012Validator:
    schema = {"$ref": f"{OPENAPI_URI}#/components/schemas/{name}"}
    return Draft202012Validator(schema, registry=registry, format_checker=FormatChecker())


def errors_of(validator: Draft202012Validator, data) -> list[str]:
    return [f"{list(e.absolute_path)}: {e.message}" for e in validator.iter_errors(data)]


def walk_dicts(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from walk_dicts(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk_dicts(v)


# (a) 모든 예시가 JSON으로 읽힘 + 모두 어딘가에서 검사됨
def test_all_examples_parse_and_are_mapped():
    files = sorted(p.name for p in EXAMPLES_DIR.glob("*.json"))
    assert files, "examples/*.json 없음"
    for name in files:
        load_json(EXAMPLES_DIR / name)
    unmapped = set(files) - set(API_EXAMPLES) - set(AGENT_IO_EXAMPLES)
    assert not unmapped, f"검사 대상에 없는 예시: {unmapped}"


def test_all_config_parse():
    for path in CONFIG_DIR.glob("*.json"):
        load_json(path)


def test_openapi_components_are_valid_schemas(openapi):
    for schema in openapi["components"]["schemas"].values():
        Draft202012Validator.check_schema(schema)


# (b) API 예시 ↔ openapi 컴포넌트
@pytest.mark.parametrize("filename,component", sorted(API_EXAMPLES.items()))
def test_api_example_matches_schema(registry, filename, component):
    data = load_json(EXAMPLES_DIR / filename)
    errs = errors_of(component_validator(registry, component), data)
    assert not errs, f"{filename} vs {component}: {errs}"


def test_schema_rejects_hidden_keys_on_locked_step(registry):
    v = component_validator(registry, "TripStepPublic")
    assert v.is_valid({"seq": 2, "status": "LOCKED"})
    for key, value in [("lat", 36.3), ("lng", 127.4), ("alight_stop", "x"), ("tags", ["a"])]:
        assert not v.is_valid({"seq": 2, "status": "LOCKED", key: value}), key
    # name은 FULL 여행에서만 (B9-3). 단계만으로는 모드를 몰라서 TripPublic이 같이 검사한다
    assert v.is_valid({"seq": 2, "status": "LOCKED", "name": "성심당 본점"})


def test_schema_rejects_name_on_open_step(registry):
    v = component_validator(registry, "TripStepPublic")
    base = {"seq": 1, "status": "OPEN", "tags": ["a"], "planned_arrive_at": "2026-12-28T10:15:00+09:00",
            "lat": 36.3, "lng": 127.4, "bus_numbers": ["30-1", "급행3", "A5"]}
    assert v.is_valid(base)
    assert v.is_valid({**base, "bus_numbers": []})
    assert v.is_valid({**base, "name": "성심당 본점"})  # FULL 여행만 (B9-3, TripPublic이 검사)
    assert not v.is_valid({**base, "alight_stop": "x"})
    # 버스 번호 칸에는 번호만 (정류장 이름·거리가 들어가면 스키마에서 떨어진다)
    for bad in ("대흥동성당", "31번", "250m", "용두사지철당간 30-1"):
        assert not v.is_valid({**base, "bus_numbers": [bad]}), bad
    locked = {"seq": 2, "status": "LOCKED"}
    assert not v.is_valid({**locked, "bus_numbers": ["31"]})  # 잠긴 단계에는 키 자체가 없다


def test_schema_trip_return_bus(registry):
    """돌아가는 길 터미널 안내 (12/21 실사용 점검).

    지역 여행은 탈 터미널·차 시각, 대전 시내는 null, 이 칸을 넣기 전 응답은 키 없음.
    """
    v = component_validator(registry, "TripPublic")
    trip = json.loads((CONTRACTS / "examples" / "trip_public.json").read_text(encoding="utf-8"))
    bus = {"mode": "시외버스", "from_terminal": "부여시외버스터미널", "to_terminal": "대전서남부터미널",
           "planned_depart_at": "2026-12-28T15:50:00+09:00", "fare": 9600}
    assert v.is_valid({**trip, "region": "부여", "return_bus": bus})
    assert v.is_valid({**trip, "return_bus": {**bus, "fare": None}})
    assert v.is_valid({**trip, "return_bus": None})
    assert v.is_valid({k: x for k, x in trip.items() if k != "return_bus"})  # 넣기 전 서버 응답과 호환
    for drop in ("from_terminal", "planned_depart_at"):
        assert not v.is_valid({**trip, "return_bus": {k: x for k, x in bus.items() if k != drop}}), drop
    assert not v.is_valid({**trip, "return_bus": {**bus, "stop_name": "x"}})


def test_schema_trip_outbound_bus(registry):
    """여행 첫 차 안내 (12/21 실사용 점검): 카드의 outbound_bus와 같은 모양. 선택 칸."""
    v = component_validator(registry, "TripPublic")
    trip = json.loads((CONTRACTS / "examples" / "trip_public.json").read_text(encoding="utf-8"))
    out = {"mode": "시외버스", "from_terminal": "대전서남부터미널", "to_terminal": "부여시외버스터미널",
           "depart_at": "2026-12-28T09:30:00+09:00", "arrive_at": "2026-12-28T10:57:00+09:00", "fare": 9600}
    assert v.is_valid({**trip, "region": "부여", "outbound_bus": out})
    assert v.is_valid({**trip, "outbound_bus": None})
    assert v.is_valid({k: x for k, x in trip.items() if k != "outbound_bus"})  # 넣기 전 서버 응답과 호환
    assert not v.is_valid({**trip, "outbound_bus": {k: x for k, x in out.items() if k != "depart_at"}})
    assert not v.is_valid({**trip, "outbound_bus": {**out, "platform": "3"}})


def test_schema_chat_proposal_only_with_its_kind(registry):
    """제안은 PROPOSAL에만 있고, 장소를 드러내는 다른 칸은 스키마가 막는다."""
    v = component_validator(registry, "TripChatResponse")
    ask, got = (load_json(EXAMPLES_DIR / f"trip_chat_response_{k}.json") for k in ("ask", "proposal"))
    assert not v.is_valid({**ask, "proposal": got["proposal"]})
    assert not v.is_valid({k: x for k, x in got.items() if k != "proposal"})
    for key in ("place_id", "lat", "alight_stop"):
        assert not v.is_valid({**got, "proposal": {**got["proposal"], key: "x"}}), key
    assert "name" not in got["proposal"]  # 예시는 PARTIAL 여행


def test_chat_limits_match_rules(openapi):
    rules, schemas = load_json(CONFIG_DIR / "rules.json"), openapi["components"]["schemas"]
    ask = schemas["TripChatRequest"]["properties"]
    assert ask["message"]["maxLength"] == rules["chat_message_max_chars"]
    assert ask["history"]["maxItems"] == rules["chat_history_max_turns"]
    assert schemas["ChatTurn"]["properties"]["text"]["maxLength"] == rules["chat_message_max_chars"]


def test_schema_card_modes_are_exclusive(registry):
    full = load_json(EXAMPLES_DIR / "generate_response_full.json")["cards"][0]
    v = component_validator(registry, "CourseCard")
    assert v.is_valid(full)
    random_card = {k: val for k, val in full.items() if k != "places"}
    assert v.is_valid(random_card)
    assert not v.is_valid({**full, "category_sequence": ["역사·유산"]})
    assert not v.is_valid({**random_card, "food_estimate": 10000})


def test_error_example_and_generate_request_party(registry):
    v = component_validator(registry, "GenerateRequest")
    req = load_json(EXAMPLES_DIR / "generate_request.json")
    assert not v.is_valid({**req, "male_count": 0, "female_count": 0})
    assert not v.is_valid({**req, "region": "대전"})


# (c) agent_io 예시 ↔ pydantic
@pytest.mark.parametrize("filename,model", sorted(AGENT_IO_EXAMPLES.items(), key=lambda kv: kv[0]))
def test_agent_io_example_validates(filename, model):
    model.model_validate(load_json(EXAMPLES_DIR / filename))


def test_agent_io_generate_request_matches_api_example():
    req = agent_io.GenerateRequest.model_validate(load_json(EXAMPLES_DIR / "generate_request.json"))
    assert req.lang == "ko"
    with pytest.raises(ValueError):
        agent_io.GenerateRequest.model_validate({**req.model_dump(mode="json"), "male_count": 0,
                                                 "female_count": 0})


def test_agent_io_validation_result_consistency():
    data = load_json(EXAMPLES_DIR / "agent_io_validation_result.json")
    with pytest.raises(ValueError):
        agent_io.ValidationResult.model_validate({**data, "passed": True})


def test_agent_io_exports():
    for name in ["GenerateRequest", "Candidate", "PlanDraft", "ValidationResult", "TravelLeg", "PlanResult",
                 "StepMaterial", "ListCandidatesInput", "GetTravelInput", "ValidatePlanInput"]:
        assert name in agent_io.__all__


# (d) RANDOM 카드·잠긴 단계에 장소 키가 없음
def test_random_cards_have_no_place_keys():
    resp = load_json(EXAMPLES_DIR / "generate_response_random.json")
    assert resp["reveal_mode"] == "RANDOM"
    for card in resp["cards"]:
        assert "places" not in card and "category_sequence" not in card
        for d in walk_dicts(card):
            assert not (HIDDEN_PLACE_KEYS & d.keys()), d
    mixed = load_json(EXAMPLES_DIR / "generate_response_mixed.json")["cards"][2]
    assert "places" not in mixed and "category_sequence" not in mixed


def test_partial_cards_have_no_place_names():
    for card in load_json(EXAMPLES_DIR / "generate_response_partial.json")["cards"]:
        assert "places" not in card
        for d in walk_dicts(card):
            assert "name" not in d


@pytest.mark.parametrize("filename",
                         ["trip_public.json", "trip_create_response.json", "trip_public_partial.json"])
def test_locked_steps_have_no_place_keys(filename):
    data = load_json(EXAMPLES_DIR / filename)
    trip = data.get("trip", data)
    shown = {"name"} if trip["reveal_mode"] == "FULL" else set()  # B9-3: FULL은 이름만 미리 보인다
    locked = [s for s in trip["steps"] if s["status"] == "LOCKED"]
    assert locked
    for step in locked:
        assert set(step) == {"seq", "status"} | shown
    for step in trip["steps"]:
        if step["status"] == "OPEN":
            assert not (({"name", "alight_stop", "missions"} - shown) & step.keys())


# (e) rules.json에 키 이름 표의 키가 모두 있음
def test_rules_has_all_keys():
    rules = load_json(CONFIG_DIR / "rules.json")
    for key in RULE_KEYS:
        node = rules
        for part in key.split("."):
            assert part in node, f"rules.json에 {key} 없음"
            node = node[part]
    assert rules["winter_months"] == [11, 12, 1, 2]
    assert rules["meal_allow_unverified"] is False
    assert "_sources" in rules


# (f) categories.json: 켜진 카테고리는 정확히 6개
def test_categories_enabled_exactly_six(openapi):
    cats = load_json(CONFIG_DIR / "categories.json")["categories"]
    enabled = {c["name_ko"] for c in cats if c["enabled"]}
    assert enabled == ENABLED_CATEGORIES
    assert len([c for c in cats if c["enabled"]]) == 6
    assert {c["name_ko"]: c["enabled"] for c in cats}.get("쇼핑·거리") is False
    codes = [c["code"] for c in cats]
    assert len(codes) == len(set(codes)) and all(code.isascii() for code in codes)
    assert set(openapi["components"]["schemas"]["CategoryName"]["enum"]) == enabled


def test_regions_config(registry, openapi):
    cfg = load_json(CONFIG_DIR / "regions.json")
    names = [r["name_ko"] for r in cfg["regions"]]
    assert names == ["대전", "서울", "인천", "수원", "평택", "양평", "원주", "영월", "정선", "태백",
                     "부산", "대구", "구미", "창원", "진주", "광주", "목포", "순천", "여수", "전주",
                     "익산", "군산", "천안", "충주",
                     "공주", "세종", "부여", "청주", "논산", "금산", "옥천", "영동", "무주",
                     "김제", "보령", "예산", "정읍", "남원", "밀양", "제천", "안동", "통영",
                     "단양", "영주", "청도", "서천", "장성", "곡성", "구례", "임실", "함안"]
    errs = errors_of(component_validator(registry, "RegionsResponse"), {"regions": cfg["regions"]})
    assert not errs, errs
    assert load_json(EXAMPLES_DIR / "regions_response.json")["regions"] == cfg["regions"]
    assert openapi["components"]["schemas"]["RegionName"]["enum"] == names


def test_intensity_and_reveal_modes(openapi):
    counts = {i["code"]: i["place_count"] for i in load_json(CONFIG_DIR / "intensity.json")["intensities"]}
    assert counts == {"HARD": 5, "NORMAL": 4, "RELAXED": 3}
    modes = [m["code"] for m in load_json(CONFIG_DIR / "reveal_modes.json")["reveal_modes"]]
    assert modes == openapi["components"]["schemas"]["RevealMode"]["enum"]
    assert list(counts) == openapi["components"]["schemas"]["Intensity"]["enum"]


def test_step_route_has_no_place_or_alight_keys(registry):
    """B9-2: 길 안내에는 장소 이름·마지막 하차 정류장 키가 아예 없다 (스키마가 막는다)."""
    v = component_validator(registry, "StepRoute")
    route = load_json(EXAMPLES_DIR / "step_route.json")
    assert v.is_valid(route)
    for extra in ({"name": "x"}, {"alight_stop": "x"}):
        assert not v.is_valid({**route, **extra})
    leg = route["legs"][1]
    assert not v.is_valid({**route, "legs": [{**leg, "alight_stop": "x"}]})
    assert not v.is_valid({**route, "legs": [{**leg, "end_name": "x"}]})
    none = load_json(EXAMPLES_DIR / "step_route_none.json")
    assert none["legs"] == [] and none["reason"] and none["attribution"] is None


def test_rules_route_numbers():
    rules = load_json(CONFIG_DIR / "rules.json")
    keys = ("kakao_route_daily_cap", "kakao_route_warn_ratio", "route_timeout_sec", "route_walk_only_m",
            "route_max_bus_names")
    for key in keys:
        assert key in rules and key in rules["_sources"], key
    assert "route_cache_min" not in rules  # 카카오 결과는 메모리에도 두지 않는다


def test_schema_name_before_arrival_only_in_full(registry):
    """B9-3: 잠긴·열린 단계의 name은 FULL 여행에서만. PARTIAL·RANDOM은 키 자체가 없다."""
    v = component_validator(registry, "TripPublic")
    full = load_json(EXAMPLES_DIR / "trip_public.json")
    assert full["reveal_mode"] == "FULL" and all("name" in s for s in full["steps"])
    assert v.is_valid(full)
    for mode in ("PARTIAL", "RANDOM"):
        assert not v.is_valid({**full, "reveal_mode": mode}), mode
        assert v.is_valid({**full, "reveal_mode": mode,
                           "steps": [{k: x for k, x in s.items() if k != "name"} for s in full["steps"]]})
    # FULL이어도 도착 전 단계에 하차 정류장·미션은 없다
    open_step, locked = full["steps"][0], full["steps"][1]
    step = component_validator(registry, "TripStepPublic")
    assert not step.is_valid({**open_step, "alight_stop": "x"})
    assert not step.is_valid({**open_step, "missions": []})
    assert not step.is_valid({**locked, "tags": ["a"]})
