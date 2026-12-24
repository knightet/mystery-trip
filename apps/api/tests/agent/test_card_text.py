"""카드 글(card_text) 테스트. 가짜 LLM, 네트워크 없음.

대전 D1(DEMO-D1)은 db/seed/example_courses.json의 코스를 장소 풀 sample에서 place_id로 바꿔 쓴다.
"""

import json
import time

import pytest
from agent_io import PlanDraft, PlanStop

from app.agent import card_text
from app.agent.card_text import (
    CardTextOutput,
    build_banned,
    check_cards,
    find_banned,
    make_card_copies,
    name_tokens,
    plans_for_copy,
)
from app.agent.diversity import load_seed_examples
from app.agent.llm import FakeLLMClient, LLMTransportError
from app.agent.pipeline import run_generation
from app.config import rules
from tests.agent.conftest import answer, disjoint_plans
from tests.agent.fake_tools import FakeTools

REGION = "대전"


@pytest.fixture
def daejeon(sample):
    return [c for c in sample.candidates if c.region == REGION]


@pytest.fixture
def d1_plans(daejeon) -> list[PlanDraft]:
    """DEMO-D1 하나 + 장소가 다른 코스 둘."""
    d1 = next(e for e in load_seed_examples(daejeon) if e.code == "DEMO-D1")
    used = {s["place_id"] for s in d1.stops}
    rest = [c for c in daejeon if c.place_id not in used]
    d1_stops = [PlanStop(place_id=s["place_id"], stay_min=s["stay_min"]) for s in d1.stops]
    plans = [PlanDraft(region=REGION, title=d1.title, stops=d1_stops)]
    for k in range(2):
        picks = rest[k * 4 : k * 4 + 4]
        stops = [PlanStop(place_id=c.place_id, stay_min=60) for c in picks]
        plans.append(PlanDraft(region=REGION, title=f"조합 {k}", stops=stops))
    return plans


def cards_json(items: list[tuple[str, str]]) -> str:
    return json.dumps(
        {"cards": [{"index": i, "title": t, "summary": s} for i, (t, s) in enumerate(items)]},
        ensure_ascii=False,
    )


GOOD_KO = [
    ("왕의 흔적을 걷는 하루", "옛 이야기를 따라 걷고 따끈한 한 그릇으로 쉬어 가요"),
    ("빛과 색이 머무는 하루", "조용한 전시장에서 시작해 숨을 고르는 하루"),
    ("바람이 먼저 닿는 길", "탁 트인 풍경을 따라 천천히 걷는 하루"),
]
GOOD_EN = [
    ("A Day Of Quiet Echoes", "Wander through old stories and end with something warm"),
    ("Colors That Linger", "A gentle day of galleries and slow walks"),
    ("Where The Wind Leads", "Open views and an unhurried path"),
]


def make(request, plans, cands, responses, lang="ko", mode="PARTIAL", deadline=None):
    req = request.model_copy(update={"lang": lang, "reveal_mode": mode})
    client = FakeLLMClient(responses=list(responses))
    return make_card_copies(req, plans, cands, client=client, deadline=deadline, seed=1), client


def texts(res) -> str:
    return " ".join(f"{c.title} {c.summary}" for c in res.cards)


# ---------- 금지어 ----------


def test_name_tokens_split_parens_and_aliases():
    t = name_tokens("대전근현대사전시관(옛 충남도청사 본관)")
    assert {"대전근현대사전시관", "옛충남도청사", "충남도청"} <= t
    assert "성심당" in name_tokens("성심당 본점")
    assert all(len(x) >= 2 for x in name_tokens("소제동 철도관사촌(솔랑시울길)"))


def test_region_names_come_from_regions_json_without_duplicates():
    from app.config import load

    for r in load("regions.json")["regions"]:
        assert r["name_ko"] in card_text.REGION_NAMES_KO
        assert r["name_en"] in card_text.REGION_NAMES_EN
    for names in (card_text.REGION_NAMES_KO, card_text.REGION_NAMES_EN):
        assert len(names) == len(set(names))
    assert {"천안", "아산", "보령", "영동", "무주", "김제"} <= set(card_text.REGION_NAMES_KO)
    assert {"Yeongdong", "Muju", "Gimje"} <= set(card_text.REGION_NAMES_EN)


def test_find_banned_ignores_spaces_and_catches_regions_and_stations(daejeon):
    b = build_banned(daejeon)
    assert find_banned("성 심 당 빵", b)  # 공백을 빼고 비교
    assert find_banned("보운대 전망대", b)
    regions = (
        "대전", "공주", "세종", "부여", "청주", "논산", "금산", "옥천",
        "영동", "무주", "김제", "천안", "아산", "보령",
    )  # fmt: skip
    for region in regions:
        assert find_banned(f"{region}에서", b), region
    for region in ("Yeongdong", "Muju", "Gimje"):
        assert find_banned(f"A day in {region}", b), region
    assert find_banned("대전역에서 출발", b)  # 지역 이름이 겹쳐도 걸린다
    assert find_banned("서울역 근처", b)  # ○○역 꼴
    assert find_banned("공주종합버스터미널", b)  # data/terminals.csv
    assert find_banned("Daejeon Station", b)
    assert find_banned("a quiet day of 지역 축제", b) == []


def test_common_words_ending_in_yeok_are_not_stations(daejeon):
    b = build_banned(daejeon)
    for word in ("관광지역", "조용한 구역", "새로운영역", "특수 지역", "광역", "번역"):
        assert find_banned(f"{word}에서 쉬어 가요", b) == [], word
    assert find_banned("강릉역", b) == ["강릉역"]  # 진짜 역 이름은 그대로 걸린다


def test_station_names_with_particles_and_ambiguous_endings(daejeon):
    b = build_banned(daejeon)
    stations = ("강릉역에서 출발", "강릉역은 붐벼요", "강릉역으로", "서전역 근처", "신대역", "충주터미널에서")
    for text in stations:
        assert find_banned(text, b), text
    for text in ("역사 이야기", "역할 놀이", "강릉역사 박물관 같은 곳"):  # 낱말 일부는 건너뛴다
        assert find_banned(text, b) == [], text


# ---------- 코스 정보 ----------


def test_plans_for_copy_has_no_names_ids_or_regions(daejeon, d1_plans):
    b = build_banned(daejeon)
    rows = plans_for_copy(d1_plans, daejeon, b, reveal_mode="PARTIAL", seed=1)
    raw = json.dumps(rows, ensure_ascii=False)
    assert find_banned(raw, b) == []
    for p in d1_plans:
        assert all(s.place_id not in raw for s in p.stops)
    assert "region" not in raw and '"name"' not in raw
    d1 = rows[0]
    assert all("draft_title" not in r for r in rows)  # 코스 고르기가 붙인 제목은 보내지 않는다
    assert d1["index"] == 0 and d1["focus"][0] == "자연·풍경"
    assert set(d1["stops"][0]) >= {"categories", "hidden_level", "indoor"}


def test_tag_material_segments_with_names_are_dropped(daejeon, d1_plans):
    mat = {"tag_material": "백제 왕릉 | 성심당 줄 서는 빵 | 금빛 유물"}
    cands = [c.model_copy(update=mat) if c.name == "성심당 본점" else c for c in daejeon]
    rows = plans_for_copy(d1_plans, cands, build_banned(cands), reveal_mode="FULL", seed=1)
    mats = [s.get("tag_material") for s in rows[0]["stops"]]
    assert "백제 왕릉 | 금빛 유물" in mats


def test_random_shuffles_stops_but_not_other_modes(daejeon, d1_plans):
    b = build_banned(daejeon)
    kw = dict(seed=3)
    plain = plans_for_copy(d1_plans, daejeon, b, reveal_mode="PARTIAL", **kw)
    rand = plans_for_copy(d1_plans, daejeon, b, reveal_mode="RANDOM", **kw)
    again = plans_for_copy(d1_plans, daejeon, b, reveal_mode="RANDOM", **kw)
    assert rand == again  # 같은 seed면 같은 순서
    key = lambda rows: [[s["categories"] for s in r["stops"]] for r in rows]  # noqa: E731
    assert key(rand) != key(plain)
    assert sorted(map(str, key(rand)[0])) == sorted(map(str, key(plain)[0]))


# ---------- 만들기 ----------


def test_d1_ko_text_has_no_place_names_and_retries_on_name(request_normal, daejeon, d1_plans):
    bad = cards_json([("성심당 빵과 소제동", GOOD_KO[0][1]), *GOOD_KO[1:]])
    res, client = make(request_normal, d1_plans, daejeon, [bad, cards_json(GOOD_KO)])
    assert res.source == "llm" and res.calls == 2
    assert find_banned(texts(res), build_banned(daejeon)) == []
    retry_user = client.calls[1]["user"]
    assert "[이전 답의 문제" in retry_user and "성심당" in retry_user
    first = client.calls[0]["user"]
    assert find_banned(first, build_banned(daejeon)) == []  # LLM에 보낸 글에도 이름이 없다
    assert "{{" not in first and "{{" not in client.calls[0]["system"]
    assert request_normal.lang == "ko" and "ko" in first


def test_random_text_rejects_region_names(request_normal, daejeon, d1_plans):
    bad = cards_json([("대전 한 바퀴", GOOD_KO[0][1]), *GOOD_KO[1:]])
    res, client = make(request_normal, d1_plans, daejeon, [bad, cards_json(GOOD_KO)], mode="RANDOM")
    assert res.source == "llm" and res.calls == 2
    assert "대전" not in texts(res) and "RANDOM" in client.calls[0]["user"]
    assert "대전" in client.calls[1]["user"]  # 걸린 이유에 이름이 적혀 돌아간다


def test_non_random_modes_also_reject_region_names(request_normal, daejeon, d1_plans):
    for mode in ("FULL", "PARTIAL"):
        bad = cards_json([("금산 인삼 길", GOOD_KO[0][1]), *GOOD_KO[1:]])
        res, _ = make(request_normal, d1_plans, daejeon, [bad, cards_json(GOOD_KO)], mode=mode)
        assert res.source == "llm" and res.calls == 2


def test_en_text_is_clean_and_checked_in_english(request_normal, daejeon, d1_plans):
    b = build_banned(daejeon)
    bad = [
        cards_json([("Daejeon Station Walk", GOOD_EN[0][1]), *GOOD_EN[1:]]),  # 지역·역 이름
        cards_json([("한글 섞임", GOOD_EN[0][1]), *GOOD_EN[1:]]),  # 한글
        cards_json([(GOOD_EN[0][0], "word " * 30), *GOOD_EN[1:]]),  # 단어 수 초과
    ]
    res, _ = make(request_normal, d1_plans, daejeon, bad, lang="en", mode="RANDOM")
    assert res.source == "template" and res.calls == 3
    assert "Mystery Trip" in res.cards[0].title and res.cards[0].summary == card_text.TEMPLATE_EN_SUMMARY
    ok, client = make(request_normal, d1_plans, daejeon, [cards_json(GOOD_EN)], lang="en", mode="RANDOM")
    assert ok.source == "llm" and ok.calls == 1
    assert find_banned(texts(ok), b) == [] and "Daejeon" not in texts(ok)
    assert "en" in client.calls[0]["user"] and "words" not in client.calls[0]["user"]


def test_template_titles_ko_and_en_use_focus(request_normal, daejeon, d1_plans):
    ko = card_text.template_copies(d1_plans, daejeon, "ko")
    en = card_text.template_copies(d1_plans, daejeon, "en")
    assert ko[0].title == "자연·풍경 미스터리 코스" and ko[0].summary == "어디로 갈지는 도착해서 알게 돼요"
    assert en[0].title == "Nature & Scenery Mystery Trip"
    assert en[0].summary == "You'll find out where you are when you arrive"
    b = build_banned(daejeon)
    assert all(find_banned(f"{c.title} {c.summary}", b) == [] for c in [*ko, *en])


def test_template_titles_get_numbers_only_when_duplicated(daejeon, d1_plans):
    same = [d1_plans[0], d1_plans[0].model_copy(), d1_plans[0].model_copy()]
    ko = card_text.template_copies(same, daejeon, "ko")
    en = card_text.template_copies(same, daejeon, "en")
    assert [c.title for c in ko] == [f"자연·풍경 미스터리 코스 {n}" for n in (1, 2, 3)]
    assert [c.title for c in en] == [f"Nature & Scenery Mystery Trip {n}" for n in (1, 2, 3)]
    mixed = card_text.template_copies([d1_plans[0], d1_plans[0], d1_plans[1]], daejeon, "ko")
    titles = [c.title for c in mixed]
    assert titles[:2] == ["자연·풍경 미스터리 코스 1", "자연·풍경 미스터리 코스 2"]
    assert not titles[2].endswith(("1", "2", "3")) and len(set(titles)) == 3


def test_llm_keeps_failing_ends_with_template(request_normal, daejeon, d1_plans):
    bad = cards_json([("성심당", "소제동"), *GOOD_KO[1:]])
    res, client = make(request_normal, d1_plans, daejeon, [bad, "not json", bad, bad])
    assert res.source == "template" and res.calls == 3  # 첫 호출 + copy_max_retries(2)
    assert len(client.calls) == 3 and res.problems
    assert [c.index for c in res.cards] == [0, 1, 2]


def test_transport_error_goes_straight_to_template(request_normal, daejeon, d1_plans):
    res, client = make(request_normal, d1_plans, daejeon, [LLMTransportError("x")] * 4)
    assert res.source == "template" and res.calls == 1


def test_no_time_left_uses_template_without_calling(request_normal, daejeon, d1_plans):
    late = time.monotonic() - 1
    res, client = make(request_normal, d1_plans, daejeon, [cards_json(GOOD_KO)], deadline=late)
    assert res.source == "template" and client.calls == []


def test_unexpected_error_never_raises(request_normal, daejeon, d1_plans, monkeypatch):
    monkeypatch.setattr(card_text, "build_banned", lambda c: 1 / 0)
    res, _ = make(request_normal, d1_plans, daejeon, [cards_json(GOOD_KO)])
    assert res.source == "template" and len(res.cards) == 3


# ---------- 코드 검사 ----------


def test_check_cards_format_and_length(daejeon):
    b = build_banned(daejeon)
    ok = CardTextOutput.model_validate_json(cards_json(GOOD_KO))
    assert check_cards(ok, 3, "ko", b) == []
    assert any("길이" in p for p in check_cards(ok, 2, "ko", b))
    dup = CardTextOutput.model_validate_json(cards_json(GOOD_KO).replace('"index": 2', '"index": 1'))
    assert any("index" in p for p in check_cards(dup, 3, "ko", b))
    limits = card_text.copy_limits()
    long_title = CardTextOutput.model_validate_json(
        cards_json([("가" * (limits["title_max_chars"] + 1), GOOD_KO[0][1]), *GOOD_KO[1:]])
    )
    assert any("너무 길다" in p for p in check_cards(long_title, 3, "ko", b))
    long_sum = CardTextOutput.model_validate_json(
        cards_json([(GOOD_KO[0][0], "나" * (limits["summary_max_chars"] + 1)), *GOOD_KO[1:]])
    )
    assert any("너무 길다" in p for p in check_cards(long_sum, 3, "ko", b))
    empty = CardTextOutput.model_validate_json(cards_json([("", "x"), *GOOD_KO[1:]]))
    assert any("비어" in p for p in check_cards(empty, 3, "ko", b))


def test_limits_come_from_rules_json():
    assert set(card_text.COPY_LIMIT_KEYS) <= set(rules())  # 키가 rules.json에 있어야 한다
    assert card_text.copy_limits() == {k: int(rules()[k]) for k in card_text.COPY_LIMIT_KEYS}
    assert card_text.copy_limits() == {
        "title_max_chars": 20,
        "summary_max_chars": 45,
        "title_max_words": 6,
        "summary_max_words": 18,
        "copy_max_retries": 2,
        "copy_deadline_margin_sec": 5,
        "copy_min_call_sec": 3,
    }


def test_changing_rules_json_value_changes_limits(monkeypatch):
    monkeypatch.setitem(rules(), "title_max_chars", 7)  # 테스트가 끝나면 원래 값으로 돌아온다
    assert card_text.copy_limits()["title_max_chars"] == 7


# ---------- 마감 ----------


class FakeClock:
    """monotonic 대신 쓰는 가짜 시계. 실제로 기다리지 않는다."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class SlowCardClient:
    """카드 글 호출은 timeout만큼 가짜 시계를 흘린 뒤 시간 초과로 실패한다. 그 밖의 호출은 바로 답한다."""

    def __init__(self, clock, planned):
        self.clock, self.planned, self.timeouts = clock, planned, []

    def complete(self, system, user, *, json_schema, timeout_sec, max_output_tokens):
        if json_schema.get("title") != "CardTextOutput":
            return self.planned
        self.timeouts.append(timeout_sec)
        self.clock.now += timeout_sec
        raise LLMTransportError("시간 초과")


def test_slow_card_llm_stays_inside_deadline(request_normal, daejeon, d1_plans, monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(card_text.time, "monotonic", clock)
    deadline = clock.now + 30
    client = SlowCardClient(clock, "")
    req = request_normal.model_copy(update={"lang": "en"})
    res = make_card_copies(req, d1_plans, daejeon, client=client, deadline=deadline)
    assert res.source == "template" and len(res.cards) == 3
    assert client.timeouts and clock.now <= deadline - card_text.copy_limits()["copy_deadline_margin_sec"]
    assert all(t <= 30 for t in client.timeouts)


def test_slow_card_llm_with_bad_answers_and_retries_stays_inside_deadline(
    request_normal, daejeon, d1_plans, monkeypatch
):
    """형식 재요청 + 네트워크 재시도를 다 써도 마감을 넘지 않는다."""
    clock = FakeClock()
    monkeypatch.setattr(card_text.time, "monotonic", clock)

    class Client:
        n = 0

        def complete(self, system, user, *, json_schema, timeout_sec, max_output_tokens):
            Client.n += 1
            clock.now += timeout_sec  # 매번 주어진 시간을 다 쓴다 (가장 느린 경우)
            if Client.n % 2:
                raise LLMTransportError("시간 초과")
            return "not json"

    deadline = clock.now + 40
    res = make_card_copies(request_normal, d1_plans, daejeon, client=Client(), deadline=deadline)
    assert res.source == "template" and clock.now <= deadline


def test_not_enough_time_never_calls_llm(request_normal, daejeon, d1_plans, monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(card_text.time, "monotonic", clock)
    client = FakeLLMClient(responses=[cards_json(GOOD_KO)])
    lim = card_text.copy_limits()
    deadline = clock.now + lim["copy_deadline_margin_sec"] + 1  # 여유분을 빼면 거의 없다
    res = make_card_copies(request_normal, d1_plans, daejeon, client=client, deadline=deadline)
    assert res.source == "template" and client.calls == []


def test_pipeline_slow_card_llm_still_returns_three_courses_in_time(
    request_normal, region_candidates, monkeypatch
):
    clock = FakeClock()
    monkeypatch.setattr(card_text.time, "monotonic", clock)  # time 모듈 하나라 pipeline도 같은 시계를 본다
    req = request_normal.model_copy(update={"lang": "en"})
    planned = answer(disjoint_plans(region_candidates, "공주", COUNT))
    client = SlowCardClient(clock, planned)
    start = clock.now
    run = run_generation(
        req, FakeTools(request=req, candidates=region_candidates), client=client, deadline_sec=30
    )
    assert run.result.ok and len(run.result.plans) == 3 and len(run.result.checks) == 3
    assert all("Mystery Trip" in p.title for p in run.result.plans)
    assert run.log.card_copy_source == "template" and clock.now - start <= 30
    assert client.timeouts  # 느린 호출을 실제로 시도했다


# ---------- 파이프라인 ----------

COUNT = 4


def _run(request, cands, responses, **req_update):
    req = request.model_copy(update=req_update)
    tools = FakeTools(request=req, candidates=cands)
    client = FakeLLMClient(responses=list(responses))
    return run_generation(req, tools, client=client), client


def test_pipeline_adds_card_copy_after_all_three_pass(request_normal, region_candidates):
    planned = answer(disjoint_plans(region_candidates, "공주", COUNT))
    run, client = _run(request_normal, region_candidates, [planned, cards_json(GOOD_KO)])
    assert run.result.ok and [p.title for p in run.result.plans] == [t for t, _ in GOOD_KO]
    log = run.log
    assert log.card_copy_source == "llm" and log.card_copy_calls == 1
    assert [c["summary"] for c in log.card_copy] == [s for _, s in GOOD_KO]
    assert log.llm_calls == 1  # 코스 조합 호출 수와 따로 센다
    assert len(client.calls) == 2


def test_pipeline_card_failure_keeps_three_courses_with_template_titles(request_normal, region_candidates):
    planned = answer(disjoint_plans(region_candidates, "공주", COUNT))
    # 카드 답은 일부러 주지 않는다
    run, _ = _run(request_normal, region_candidates, [planned], lang="en", reveal_mode="RANDOM")
    assert run.result.ok and len(run.result.plans) == 3 and len(run.result.checks) == 3
    assert all("Mystery Trip" in p.title for p in run.result.plans)
    assert run.log.card_copy_source == "template"
    assert all(c["summary"] == card_text.TEMPLATE_EN_SUMMARY for c in run.log.card_copy)


def test_pipeline_no_card_copy_when_courses_not_ready(request_normal, region_candidates):
    req = request_normal
    tools = FakeTools(request=req, candidates=region_candidates, always_fail=True)
    client = FakeLLMClient(responder=lambda s, u: answer(disjoint_plans(region_candidates, "공주", COUNT)))
    run = run_generation(req, tools, client=client)
    assert not run.result.ok and run.log.card_copy == [] and run.log.card_copy_source is None
    assert all(c["json_schema"].get("title") != "CardTextOutput" for c in client.calls)

# ---------- 시설 종류 ----------


def _named(base, name, category="역사·유산", material=None):
    return base.model_copy(
        update={"place_id": name, "name": name, "categories": [category], "tag_material": material}
    )


def _rows(cands, mode):
    stops = [PlanStop(place_id=c.place_id, stay_min=60) for c in cands]
    plan = PlanDraft(region=REGION, title="x", stops=stops)
    return plans_for_copy([plan], cands, build_banned(cands), reveal_mode=mode, seed=1)


@pytest.fixture
def typed(daejeon):
    b = daejeon[0]
    return [
        _named(b, "영동향교"),
        _named(b, "황간향교"),
        _named(b, "월영산 출렁다리", "액티비티"),
        _named(b, "카페 벨리", "맛집·카페"),
        _named(b, "온천칼국수 (봉명동)", "맛집·카페"),
        _named(b, "공원당", "맛집·카페"),
    ]


@pytest.mark.parametrize("mode", ["PARTIAL", "RANDOM"])
def test_hidden_modes_never_send_names(typed, daejeon, d1_plans, mode):
    for rows, cands in ((_rows(typed, mode), typed), (
        plans_for_copy(d1_plans, daejeon, build_banned(daejeon), reveal_mode=mode, seed=1), daejeon
    )):
        raw = json.dumps(rows, ensure_ascii=False)
        assert '"name"' not in raw
        assert find_banned(raw, build_banned(cands)) == []
        assert all(c.name not in raw for c in cands)
    assert ('"type"' in json.dumps(_rows(typed, mode))) == (mode == "PARTIAL")


def test_types_per_mode(typed):
    partial = [s.get("type") for s in _rows(typed, "PARTIAL")[0]["stops"]]
    assert partial == ["향교", "향교", None, "카페", "식당", "먹을 곳"]  # 드문 시설(출렁다리)은 카테고리만
    full = _rows(typed, "FULL")[0]["stops"]
    assert [s["name"] for s in full] == [c.name for c in typed]
    assert [s.get("type") for s in full] == partial


@pytest.mark.parametrize("word", [*card_text.FACILITY_WORDS, "카페", "식당", "먹을 곳"])
def test_type_words_are_not_banned(daejeon, word):
    cands = [_named(daejeon[0], f"가나 {word}"), _named(daejeon[0], f"다라마{word}")]
    assert find_banned(f"{word}에서 쉬는 날", build_banned(cands)) == []


@pytest.mark.parametrize("mode", ["FULL", "PARTIAL", "RANDOM"])
def test_quiet_place_is_marked_on_the_course(daejeon, mode):
    quiet = [_named(daejeon[0], "칠백의총"), _named(daejeon[0], "영동향교")]
    assert _rows(quiet, mode)[0]["quiet"] is True
    assert "quiet" not in _rows(quiet[1:], mode)[0]

# ---------- 문장 모양·추모·태그 검사 ----------


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_title_form_depends_on_seed_and_region(typed, lang):
    plan = PlanDraft(region=REGION, title="x", stops=[PlanStop(place_id=typed[0].place_id, stay_min=60)])

    def form(seed, mode="PARTIAL", region=REGION):
        p = plan.model_copy(update={"region": region})
        rows = plans_for_copy([p], typed, build_banned(typed), reveal_mode=mode, seed=seed, lang=lang)
        return rows[0].get("title_form")

    forms = card_text.TITLE_FORMS[lang]
    assert len(forms) == 4 and form(1) == form(1) and form(1, "FULL") == form(1)
    assert {form(s) for s in range(40)} == set(forms)
    assert len({form(1, region=r) for r in ("대전", "공주", "부여", "청주", "세종", "영동")}) > 1
    assert form(1, "RANDOM") is None


def test_only_one_of_its_kind_is_not_told_in_partial(daejeon):
    """지역이 보이면 '남원 + 미술관'만으로 어디인지 안다. 하나뿐인 시설은 종류를 뺀다."""
    b = daejeon[0]
    cands = [
        _named(b, "가나미술관", "전시·예술", material="큰 그림"),
        _named(b, "다라향교"), _named(b, "마바향교"),
    ]
    art, *schools = _rows(cands, "PARTIAL")[0]["stops"]
    assert "type" not in art
    assert [s["type"] for s in schools] == ["향교", "향교"]
    assert _rows(cands, "FULL")[0]["stops"][0]["type"] == "미술관"  # 이름이 다 보이는 카드는 그대로


@pytest.mark.parametrize(("mode", "told"), [("FULL", "천체투영관"), ("PARTIAL", None), ("RANDOM", None)])
def test_material_of_a_place_is_told_only_when_its_name_is_shown(daejeon, mode, told):
    """'대전 + 천체투영관'이면 어디인지 안다. 재료는 그 장소만의 특징이라 숨기는 카드에는 주지 않는다."""
    cands = [_named(daejeon[0], "가나천문대", material="천체투영관"), _named(daejeon[0], "다라향교")]
    assert [s.get("tag_material") for r in _rows(cands, mode) for s in r["stops"] if "tag_material" in s] == (
        [told] if told else [])


@pytest.mark.parametrize(
    ("mode", "lang", "first", "calls"),
    [
        ("PARTIAL", "ko", "식사하고 미술관 보기", 2),
        ("PARTIAL", "en", "Lunch Before the Art Museum", 2),
        ("PARTIAL", "ko", "식사하고 향교 보기", 1),  # 향교는 두 곳이라 어디인지 모른다
        ("PARTIAL", "en", "Sparkling Winter Lunch", 1),
        ("FULL", "ko", "식사하고 미술관 보기", 1),
    ],
)
def test_title_naming_the_only_one_is_written_again(request_normal, daejeon, mode, lang, first, calls):
    b = daejeon[0]
    cands = [_named(b, "가나미술관", "전시·예술"), _named(b, "다라향교"), _named(b, "마바향교"),
             _named(b, "사아공원", "자연·풍경")]
    stops = [PlanStop(place_id=c.place_id, stay_min=60) for c in cands]
    plan = PlanDraft(region=REGION, title="x", stops=stops)
    ok = "그림 보고 한 끼" if lang == "ko" else "Paintings and Lunch"
    client = FakeLLMClient([cards_json([(first, ok)]), cards_json([(ok, ok)])])
    req = request_normal.model_copy(update={"reveal_mode": mode, "lang": lang})
    got = make_card_copies(req, [plan], cands, client=client)
    assert (got.source, got.calls, got.cards[0].title) == ("llm", calls, ok if calls == 2 else first)


def test_every_facility_word_has_an_english_one():
    assert set(card_text.FACILITY_WORDS_EN) == set(card_text.FACILITY_WORDS)


def test_peace_park_is_quiet_by_name_only(daejeon):
    assert _rows([_named(daejeon[0], "노근리평화공원")], "PARTIAL")[0]["quiet"] is True
    other = _named(daejeon[0], "영동향교", material="평화공원 가는 길")
    assert "quiet" not in _rows([other], "PARTIAL")[0]


@pytest.mark.parametrize("word", ["기념관", "문학관", "수목원", "칼국수", "해장국"])
def test_extra_words_are_allowed_for_cards_only(daejeon, word):
    name = f"가나다 {word}"
    assert word in name_tokens(name)  # 태그·미션 검사(name_tokens 기본값)는 전처럼 막는다
    cands = [_named(daejeon[0], name)]
    assert find_banned(word, build_banned(cands)) == []

@pytest.mark.parametrize(
    ("name", "word"), [("정지용 생가·문학관", "문학관"), ("매향 (막국수·냉면)", "냉면")]
)
def test_split_name_part_that_is_a_type_word_is_allowed_for_cards(daejeon, name, word):
    cands = [_named(daejeon[0], name)]
    assert find_banned(f"{word} 보고 쉬는 날", build_banned(cands)) == []
    assert find_banned(name, build_banned(cands))  # 전체 이름은 계속 막는다
    assert word in name_tokens(name)  # 태그·미션 검사는 전과 같다
