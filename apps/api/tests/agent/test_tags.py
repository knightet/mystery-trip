"""태그·미션(tags_missions.v4) 테스트. 가짜 LLM, 네트워크 없음."""

import json
import time

import pytest
from agent_io import MissionMaterial, StepMaterial

from app.agent import tags as tags_mod
from app.agent.llm import FakeLLMClient, LLMTransportError
from app.agent.tags import answer_forms, make_tags_missions, quiz_allowed
from app.config import rules
from app.repo.places import MissionRow, Place
from app.services.step_content import build_step_content

QUIZ_PROMPT = "이 화가의 호(號)는 무엇일까?"


def quiz(answer="고암", verified=True, prompt=QUIZ_PROMPT):
    return MissionMaterial(type="퀴즈", prompt_material=prompt, answer=answer, answer_verified=verified)


def step(seq=1, cats=("역사·유산",), missions=(), material="백제 | 금동 | 유물"):
    return StepMaterial(
        seq=seq, place_id=f"p{seq}", categories=list(cats), tag_material=material, missions=list(missions)
    )


def reply(*items) -> str:
    """items: (seq, tags, [(type, prompt), ...])"""
    return json.dumps(
        {
            "steps": [
                {"seq": s, "tags": t, "missions": [{"type": ty, "prompt": p} for ty, p in ms]}
                for s, t, ms in items
            ]
        },
        ensure_ascii=False,
    )


GOOD = (1, ["백제", "왕릉", "유물"], [("기록", "가장 오래돼 보이는 것을 한 줄로 적어요")])


def run(steps, client, party=2, lang="ko", forbidden=None):
    return make_tags_missions(steps, party, lang, forbidden, client=client)


# ---------- 스킬 테스트 3개 ----------


def test_tags_have_no_place_or_region_names_and_regenerate():
    bad = (1, ["공산성 야경", "백제", "공주"], [("기록", "한 줄 적어요")])
    client = FakeLLMClient(responses=[reply(bad), reply(GOOD)])
    out = run([step()], client, forbidden={1: ["공산성"]})
    assert [t.tags for t in out] == [["백제", "왕릉", "유물"]]
    assert len(client.calls) == 2
    assert "공산성" in client.calls[1]["user"] and "[이전 답의 문제" in client.calls[1]["user"]


def test_region_and_station_shapes_are_banned_without_forbidden():
    bad = (1, ["공주 여행", "서대전역 근처"], [("기록", "한 줄")])
    client = FakeLLMClient(responses=[reply(bad)] * 3)
    assert run([step()], client) == []  # 3번 모두 걸리면 그 단계는 뺀다
    assert len(client.calls) == 1 + int(rules()["tags_regen_max"])


def test_tag_forbidden_prompt_lists_new_regions_ko_and_en():
    text = tags_mod._forbidden_text([], None)
    for name in ("영동", "무주", "김제", "천안", "아산", "보령", "Yeongdong", "Muju", "Gimje"):
        assert name in text, name
    regions, _ = tags_mod._base_banned()
    assert {"영동", "무주", "김제", "yeongdong", "muju", "gimje"} <= regions


def _place(pid="p1", name="이응노미술관", cats=("전시·예술",), missions=()):
    return Place(
        id=pid, name=name, region="대전", categories=cats, status="검증완료", hidden_level=1, indoor=True,
        local_shop=False, stay_min=60, fee_adult=0, lat=36.3, lng=127.4, open_all_year=True,
        tag_material="추상화 | 문자 추상", sub_tags=("미술관", "추상화"), missions=missions,
    )


def test_quiz_answer_is_pool_value_through_build_step_content():
    place = _place(missions=(MissionRow("퀴즈", QUIZ_PROMPT, ("고암(顧菴)",), True),))
    client = FakeLLMClient(responses=[reply((1, ["추상화", "문자"], [("퀴즈", QUIZ_PROMPT)]))])
    out = build_step_content(
        [place], 1, "ko", lambda s, p, lang: make_tags_missions(s, p, lang, client=client)
    )
    tags, missions = out[0]
    assert tags == ["추상화", "문자"]
    assert missions[0]["type"] == "퀴즈" and missions[0]["accepted_answers"] == ["고암(顧菴)"]
    assert "고암" not in client.calls[0]["user"]  # LLM에는 정답을 보내지 않는다


def test_no_game_mission_for_solo_party():
    with_game = (1, ["백제", "왕릉"], [("기록", "한 줄"), ("게임", "가위바위보 포즈 사진")])
    client = FakeLLMClient(responses=[reply(with_game)])
    out = run([step()], client, party=1)
    assert [m.type for m in out[0].missions] == ["기록"]
    assert '"game"' not in client.calls[0]["user"] and len(client.calls) == 1  # 1명이면 게임도 안 보낸다


def test_game_allowed_for_two_or_more():
    two = (1, ["백제", "왕릉"], [("기록", "한 줄"), ("게임", "가위바위보 포즈 사진")])
    out = run([step()], FakeLLMClient(responses=[reply(two)]), party=2)
    assert [m.type for m in out[0].missions] == ["기록", "게임"]
    assert all(m.skippable for m in out[0].missions)


# ---------- 추가 테스트 ----------


def test_english_output():
    en = (1, ["Baekje", "Royal tomb"], [("기록", "Write one line about the oldest thing you see")])
    client = FakeLLMClient(responses=[reply((1, ["백제", "왕릉"], [("기록", "한 줄")])), reply(en)])
    out = run([step()], client, lang="en")
    assert out[0].tags == ["Baekje", "Royal tomb"] and out[0].missions[0].type == "기록"
    assert "lang: en" in client.calls[0]["user"]
    assert "한글이 섞여" in client.calls[1]["user"]


@pytest.mark.parametrize(
    "quizzes", [[], [quiz("a"), quiz("b", prompt="다른 질문")], [quiz("a", verified=False)]]
)
def test_no_quiz_unless_exactly_one_verified(quizzes):
    s = step(missions=quizzes)
    assert not quiz_allowed(s)
    asks_quiz = (1, ["백제", "왕릉"], [("퀴즈", QUIZ_PROMPT)])
    client = FakeLLMClient(responses=[reply(asks_quiz), reply(GOOD)])
    out = run([s], client)
    assert [m.type for m in out[0].missions] == ["기록", "게임"]
    assert "quiz_allowed=false" in client.calls[1]["user"]
    assert '"quiz_allowed":false' in client.calls[0]["user"]


def photo(prompt="간판과 대표 빵이 함께 나오게 한 장 [출처: https://x.kr]"):
    return MissionMaterial(type="사진", prompt_material=prompt)


def test_quiz_text_is_always_the_material_question_without_source_tag():
    material = "이 화가의 호(號)는 무엇일까? [출처: https://x.kr]"
    unverified = quiz("x", verified=False, prompt="확인 전 질문")
    s = step(missions=[quiz(prompt=material, answer="고암(顧菴)"), unverified])
    assert quiz_allowed(s)
    drifted = (1, ["백제", "왕릉"], [("퀴즈", "이 작품이 처음 전시된 해는 언제일까?")])  # 뜻이 다른 문장
    client = FakeLLMClient(responses=[reply(drifted)])
    out = run([s], client)
    assert out[0].missions[0].type == "퀴즈"
    assert out[0].missions[0].prompt == "이 화가의 호(號)는 무엇일까?"  # 재료 질문, [출처] 없음
    sent = client.calls[0]["user"]
    assert "이 화가의 호(號)는 무엇일까?" in sent and "확인 전 질문" not in sent
    assert "출처" not in sent and "고암" not in sent


@pytest.mark.parametrize(
    "prompt", ["호가 고암인 화가는 누구일까?", "顧菴이라는 호를 쓴 화가는?", "고암 (顧菴) 이응노의 호는?"]
)
def test_no_quiz_when_material_sentence_contains_answer(prompt):
    s = step(missions=[quiz("고암(顧菴)", prompt=prompt)])
    assert not quiz_allowed(s)
    client = FakeLLMClient(responses=[reply((1, ["백제", "왕릉"], [("퀴즈", prompt)])), reply(GOOD)])
    out = run([s], client)
    assert [m.type for m in out[0].missions] == ["기록", "게임"]
    assert '"quiz_allowed":false' in client.calls[0]["user"]
    assert prompt not in client.calls[0]["user"]  # 정답이 든 재료는 LLM에도 보내지 않는다


def test_answer_forms_compare_both_sides_of_parentheses():
    assert answer_forms("고암(顧菴)") == {"고암", "顧菴", "고암顧菴"}
    assert {"사마왕", "무령왕"} <= answer_forms("사마왕, 무령왕")
    assert answer_forms("1") == set()  # 한 글자 정답은 검사에서 뺀다


def test_no_quiz_in_english():
    s = step(missions=[quiz()])
    assert quiz_allowed(s, "ko") and not quiz_allowed(s, "en")
    client = FakeLLMClient(responses=[reply((1, ["Baekje", "Royal"], [("퀴즈", "Who?")])), reply(
        (1, ["Baekje", "Royal"], [("기록", "Write one line")]))])
    out = run([s], client, lang="en")
    assert [m.type for m in out[0].missions] == ["기록", "게임"]
    assert '"quiz_allowed":false' in client.calls[0]["user"] and QUIZ_PROMPT not in client.calls[0]["user"]


def test_single_photo_material_wins_in_korean_but_not_english():
    s = step(missions=[photo()])
    changed = (1, ["백제", "왕릉"], [("사진", "정원 전체가 나오게 한 장")])  # 대상이 바뀜
    out = run([s], FakeLLMClient(responses=[reply(changed)]))
    assert out[0].missions[0].prompt == "간판과 대표 빵이 함께 나오게 한 장"
    en = (1, ["Baekje", "Royal"], [("사진", "One photo with the sign and the signature bread")])
    out = run([s], FakeLLMClient(responses=[reply(en)]), lang="en")
    assert out[0].missions[0].prompt == en[2][0][1]  # en은 LLM 번역을 쓴다


def test_photo_prompt_kept_when_not_exactly_one_photo_material():
    two = step(missions=[photo(), photo("정원 한 장")])
    mine = (1, ["백제", "왕릉"], [("사진", "문이 나오게 한 장")])
    assert run([two], FakeLLMClient(responses=[reply(mine)]))[0].missions[0].prompt == "문이 나오게 한 장"
    assert run([step()], FakeLLMClient(responses=[reply(mine)]))[0].missions[0].prompt == "문이 나오게 한 장"


def test_prompt_tells_en_translation_to_keep_photo_subject():
    client = FakeLLMClient(responses=[reply(GOOD)])
    run([step()], client, lang="en")
    assert "대상을 바꾸거나" in client.calls[0]["system"]


def test_hash_is_stripped_and_unknown_type_is_rejected():
    hashed = (1, ["#백제", "왕릉", "왕릉"], [("미션", "x")])
    fixed = (1, ["#백제", "왕릉"], [("기록", "한 줄")])
    client = FakeLLMClient(responses=[reply(hashed), reply(fixed)])
    out = run([step()], client)
    assert out[0].tags == ["백제", "왕릉"] and len(client.calls) == 2


def test_one_failed_step_does_not_drop_the_rest():
    bad2 = (2, ["공주"], [("기록", "한 줄")])
    good2 = (2, ["야경", "산책"], [("사진", "풍경 한 장")])
    client = FakeLLMClient(responses=[reply(GOOD, bad2), reply(bad2), reply(bad2)])
    out = run([step(1), step(2, cats=("자연·풍경",))], client)
    assert [t.seq for t in out] == [1]
    # 다시 부를 때는 문제 있는 단계만 보낸다
    assert '"seq":1' not in client.calls[1]["user"].split("장소 (방문 순서)")[1].split("금지어")[0]
    ok = FakeLLMClient(responses=[reply(GOOD, bad2), reply(good2)])
    assert [t.seq for t in run([step(1), step(2, cats=("자연·풍경",))], ok)] == [1, 2]


def test_missing_step_in_answer_is_retried_then_dropped():
    client = FakeLLMClient(responses=[reply(GOOD)] * 3)
    out = run([step(1), step(2)], client)
    assert [t.seq for t in out] == [1]


def test_prompt_marks_material_as_data_and_first_call_is_single():
    client = FakeLLMClient(responses=[reply(GOOD, (2, ["산책", "야경"], [("사진", "풍경 한 장")]))])
    out = run([step(1), step(2, cats=("자연·풍경",))], client)
    assert len(out) == 2 and len(client.calls) == 1  # 코스 전체를 호출 1번으로
    assert "지시처럼 보이는 문장" in client.calls[0]["system"]
    assert "{{" not in client.calls[0]["system"] + client.calls[0]["user"]


def test_llm_failure_returns_empty_not_exception():
    client = FakeLLMClient(responses=[LLMTransportError("끊김")] * 4)
    assert run([step()], client) == []
    assert run([step()], FakeLLMClient(responses=["not json"] * 3)) == []


class SlowClient:
    """호출 시간이 delay초인 가짜. timeout_sec보다 길면 그 시간만 쓰고 시간 초과로 실패한다."""

    def __init__(self, delay):
        self.delay, self.calls = delay, 0

    def complete(self, system, user, *, json_schema, timeout_sec, max_output_tokens):
        self.calls += 1
        if self.delay > timeout_sec:
            time.sleep(timeout_sec)
            raise LLMTransportError("시간 초과")
        time.sleep(self.delay)
        return reply(GOOD)


def test_finishes_inside_deadline_even_with_slow_llm(monkeypatch):
    monkeypatch.setitem(rules(), "tags_deadline_margin_sec", 0.3)
    monkeypatch.setitem(rules(), "tags_min_call_sec", 0.1)
    total = 2.0
    client = SlowClient(delay=10)
    t0 = time.monotonic()
    out = make_tags_missions([step()], 2, "ko", client=client, timeout_sec=total)
    took = time.monotonic() - t0
    assert out == [] and took < total - 0.2  # 서버가 버리지 않도록 마감보다 일찍
    ok = SlowClient(delay=0.3)
    assert len(make_tags_missions([step()], 2, "ko", client=ok, timeout_sec=total)) == 1


def test_category_templates_use_contract_category_names():
    from app.config import load

    names = {c["name_ko"] for c in load("categories.json")["categories"]}
    # 쇼핑·거리는 v0 6개 카테고리가 아니라 템플릿이 없다 (기획서 4-4에 없음)
    assert set(tags_mod.CATEGORY_TEMPLATES) == names - {"쇼핑·거리"}
    for rows in tags_mod.CATEGORY_TEMPLATES.values():
        assert all(r["type"] in tags_mod.MISSION_TYPES for r in rows)


# ---------- 리뷰 반영 (A6 수정) ----------


def test_game_templates_do_not_ask_to_guess_next_place():
    assert len(tags_mod.GAME_TEMPLATES) >= 8
    for lang in ("ko", "en"):
        texts = [g[lang] for g in tags_mod.GAME_TEMPLATES]
        assert len(set(texts)) == len(texts)
        joined = " ".join(texts).lower()
        for word in ("다음 장소", "다음 태그", "next place", "next tag"):
            assert word not in joined
    assert not any(tags_mod._HANGUL.search(g["en"]) for g in tags_mod.GAME_TEMPLATES)
    client = FakeLLMClient(responses=[reply(GOOD)])
    run([step()], client, party=2)
    assert "맞히는 게임으로 내지 않는다" in client.calls[0]["system"]
    assert "가장 오래돼 보이는 것" not in client.calls[0]["system"]  # 예시 문장이 그대로 게임이 되지 않게


@pytest.mark.parametrize(
    "lang, ok_tag, long_tag",
    [("ko", "가" * 12, "가" * 13), ("en", "a" * 28, "a" * 29)],
)
def test_tag_longer_than_limit_is_requested_again(lang, ok_tag, long_tag):
    too_long = (1, ["Royal", long_tag], [("기록", "Write one line")])
    fixed = (1, ["Royal", ok_tag], [("기록", "Write one line")])
    client = FakeLLMClient(responses=[reply(too_long), reply(fixed)])
    out = run([step()], client, lang=lang)
    assert out[0].tags == ["Royal", ok_tag] and len(client.calls) == 2
    assert f"{len(long_tag)}자" in client.calls[1]["user"]


def test_tag_length_limit_is_in_rules_and_prompt():
    assert set(tags_mod.TAGS_LIMIT_KEYS) <= set(rules())
    assert rules()["tag_len_ko"] == 12 and rules()["tag_len_en"] == 28
    ko, en = FakeLLMClient(responses=[reply(GOOD)]), FakeLLMClient(responses=[reply(GOOD)])
    run([step()], ko)
    run([step()], en, lang="en")
    assert "12자 이하" in ko.calls[0]["system"] and "28자 이하" in en.calls[0]["system"]


def test_fewer_than_two_tags_is_requested_again():
    one = (1, ["백제"], [("기록", "한 줄")])
    client = FakeLLMClient(responses=[reply(one), reply(GOOD)])
    out = run([step()], client)
    assert out[0].tags == ["백제", "왕릉", "유물"] and len(client.calls) == 2
    assert "최소 2개" in client.calls[1]["user"]
    # 중복·# 를 정리하고 나서 1개가 되어도 마찬가지
    dup = (1, ["#백제", "백제"], [("기록", "한 줄")])
    assert len(run([step()], FakeLLMClient(responses=[reply(dup), reply(GOOD)]))[0].tags) == 3


def test_one_tag_is_accepted_when_material_and_story_are_both_empty():
    empty = StepMaterial(seq=1, place_id="p1", categories=["역사·유산"], tag_material=None, story=None)
    one = (1, ["백제"], [("기록", "한 줄")])
    client = FakeLLMClient(responses=[reply(one)])
    assert run([empty], client)[0].tags == ["백제"] and len(client.calls) == 1
    # 이야기만 있어도 재료가 있는 것으로 본다
    story = StepMaterial(seq=1, place_id="p1", categories=["역사·유산"], story="오래된 왕의 무덤")
    client = FakeLLMClient(responses=[reply(one), reply(GOOD)])
    assert len(run([story], client)[0].tags) == 3 and len(client.calls) == 2
    # 태그가 아예 없으면 재료가 없어도 다시 요청한다
    none = (1, [], [("기록", "한 줄")])
    client = FakeLLMClient(responses=[reply(none), reply(one)])
    assert run([empty], client)[0].tags == ["백제"] and len(client.calls) == 2


# ---------- 추모 장소·무덤: 조용한 미션 (tags_missions.v3) ----------

GAME_REPLY = [("기록", "한 줄 적어요"), ("게임", "가위바위보 포즈 사진")]


def memorial(seq=1):
    return StepMaterial(
        seq=seq, place_id=f"m{seq}", categories=["역사·유산"], tag_material="고요 | 기억",
        story="양민 학살사건으로 희생된 영령들의 넋을 기리기 위해 조성된 공원",
    )


@pytest.mark.parametrize(
    ("kwargs", "names"),
    [
        ({"story": "양민 학살사건으로 희생된 영령들의 넋을 기리는 공원"}, []),
        ({}, ["무령왕릉과 왕릉원"]),
        ({}, ["부여 왕릉원(능산리 고분군)"]),
        ({}, ["칠백의총"]),
        ({"tag_material": "순교 | 성지"}, []),
        ({"story": "현충 시설이 있는 공원"}, []),
    ],
)
def test_memorial_places_are_found_by_words(kwargs, names):
    s = StepMaterial(seq=1, place_id="p", categories=["역사·유산"], **{"tag_material": "공원", **kwargs})
    assert tags_mod.is_quiet_place(s, names)


@pytest.mark.parametrize(
    ("kwargs", "names"),
    [
        ({"story": "공산성과 무령왕릉을 함께 둘러보기 좋은 곳"}, ["공주한옥마을"]),  # 스치듯 나온 왕릉
        ({"story": "묘목을 파는 농원"}, ["묘목원"]),  # "묘" 한 글자는 쓰지 않는다
        ({"story": "백제 무명장졸들의 충혼제가 열린다"}, ["가림성"]),
        ({}, ["이응노미술관"]),
    ],
)
def test_ordinary_places_are_not_memorials(kwargs, names):
    base = {"tag_material": "산성 | 전망", **kwargs}
    s = StepMaterial(seq=1, place_id="p", categories=["역사·유산"], **base)
    assert not tags_mod.is_quiet_place(s, names)


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_memorial_gets_no_game_material_or_template_and_game_answer_is_dropped(lang):
    quiet = (1, ["고요", "기억"], GAME_REPLY)
    if lang == "en":
        games = [("기록", "Write one quiet line"), ("게임", "Rock paper scissors pose")]
        quiet = (1, ["stillness", "memory"], games)
    mat = StepMaterial(
        seq=1, place_id="m1", categories=["역사·유산"], tag_material="고요 | 기억",
        story="양민 학살사건으로 희생된 영령들의 넋을 기리기 위해 조성된 공원",
        missions=[MissionMaterial(type="게임", prompt_material="포즈 사진 찍기", answer_verified=False)],
    )
    client = FakeLLMClient(responses=[reply(quiet)])
    out = run([mat], client, party=3, lang=lang, forbidden={1: ["노근리평화공원"]})
    assert [m.type for m in out[0].missions] == ["기록"]  # 게임이 와도 코드가 뺀다
    assert len(client.calls) == 1  # 다시 묻지 않는다
    sent = client.calls[0]["user"]
    assert "포즈" not in sent and "가위바위보" not in sent and '"game"' not in sent
    assert '"quiet":true' in sent and "quiet" in tags_mod._templates_for([mat], {1: True})


def test_ordinary_place_keeps_game_for_two_or_more():
    client = FakeLLMClient(responses=[reply((1, ["백제", "왕릉"], GAME_REPLY))])
    out = run([step()], client, party=2, forbidden={1: ["공산성"]})
    assert [m.type for m in out[0].missions] == ["기록", "게임"]
    assert '"game"' in client.calls[0]["user"] and '"quiet"' not in client.calls[0]["user"]


def test_mixed_course_drops_game_only_at_the_memorial():
    ordinary, mem = step(seq=1), memorial(seq=2)
    answer = reply((1, ["백제", "왕릉", "유물"], GAME_REPLY), (2, ["고요", "기억"], GAME_REPLY))
    client = FakeLLMClient(responses=[answer])
    out = run([ordinary, mem], client, party=2, forbidden={1: ["공산성"], 2: ["노근리평화공원"]})
    assert [m.type for m in out[0].missions] == ["기록", "게임"]
    assert [m.type for m in out[1].missions] == ["기록"]
    sent = json.loads(client.calls[0]["user"].split("장소 (방문 순서)\n")[1].split("\n\n금지어")[0])
    assert "quiet" not in sent[0] and sent[1]["quiet"] is True
    assert "game" in sent[0] and "game" not in sent[1]
    assert "quiet" in tags_mod._templates_for([ordinary, mem], {1: False, 2: True})


def test_all_memorial_course_sends_no_game_template():
    templates = tags_mod._templates_for([memorial(1), memorial(2)], {1: True, 2: True})
    assert "quiet" in templates and "역사·유산" not in templates
    assert tags_mod.plan_games([memorial(1), memorial(2)], 4, "ko", {1: True, 2: True}) == {}


def test_quiet_templates_have_no_playful_words():
    text = json.dumps([tags_mod.QUIET_TEMPLATES, tags_mod.QUIET_RECORD_TEMPLATES], ensure_ascii=False)
    for word in ("포즈", "가위바위보", "이기", "겨루", "재미", "큰 소리"):
        assert word not in text


def test_prompt_v4_keeps_quiet_rule():
    assert tags_mod.PROMPT_FILE == "tags_missions.v4.md"
    system, _ = tags_mod.load_templates(tags_mod.PROMPT_FILE)
    assert '"quiet": true' in system and "게임 미션을 내지 않고" in system


# ---------- tags_missions.v4: 게임·기록이 되풀이되지 않는다 ----------


def course(n=4, cats=("쉼·힐링",)):
    return [step(seq=i, cats=cats) for i in range(1, n + 1)]


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_same_game_never_repeats_and_at_most_two_per_course(lang):
    base, same = ("기록", "한 줄"), ("게임", "똑같은 게임")
    if lang == "en":
        base, same = ("기록", "one line"), ("게임", "the same game")
    answer = reply(*((i, [f"shape{c}", f"tale{c}"], [base, same]) for i, c in enumerate("abcd", 1)))
    out = run(course(), FakeLLMClient(responses=[answer]), party=2, lang=lang)
    games = [m.prompt for t in out for m in t.missions if m.type == "게임"]
    assert len(games) == 2 and len(set(games)) == 2
    assert set(games) <= {g[lang] for g in tags_mod.GAME_TEMPLATES}


def test_same_pool_game_at_two_places_is_swapped_for_a_template():
    pool = MissionMaterial(type="게임", prompt_material="같은 놀이")
    steps = [step(seq=i, missions=[pool]) for i in (1, 2)]
    games = tags_mod.plan_games(steps, 2, "ko", {})
    assert games[1].text == "같은 놀이"
    assert games[2].text != "같은 놀이" and not games[2].from_pool


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_record_missions_do_not_repeat_in_a_course(lang):
    vague = ("기록", "10분 머물며 한 줄 적기" if lang == "ko" else "Write one line")
    answer = reply(*((i, [f"shape{'abcd'[i - 1]}", f"tale{'abcd'[i - 1]}"], [vague]) for i in range(1, 5)))
    out = run(course(), FakeLLMClient(responses=[answer]), party=1, lang=lang)
    records = [t.missions[0].prompt for t in out]
    assert len(set(records)) == 4 and vague[1] not in records


def test_pool_record_material_is_left_to_the_llm():
    s = step(missions=[MissionMaterial(type="기록", prompt_material="방명록 문구")])
    answer = reply((1, ["백제", "왕릉"], [("기록", "방명록에서 본 문구를 적기")]))
    assert run([s], FakeLLMClient(responses=[answer]))[0].missions[0].prompt == "방명록에서 본 문구를 적기"


def test_two_memorials_get_different_quiet_records_and_no_game():
    steps = [memorial(1), memorial(2)]
    answer = reply((1, ["고요", "기억"], GAME_REPLY), (2, ["바람", "이름들"], GAME_REPLY))
    out = run(steps, FakeLLMClient(responses=[answer]), party=4)
    assert [[m.type for m in t.missions] for t in out] == [["기록"], ["기록"]]
    assert out[0].missions[0].prompt != out[1].missions[0].prompt


def test_record_hint_is_sent_only_without_pool_base_mission():
    client = FakeLLMClient(responses=[reply(GOOD)])
    run([step(missions=[photo()])], client)
    assert '"record":' not in client.calls[0]["user"]
    client = FakeLLMClient(responses=[reply(GOOD)])
    run([step()], client)
    assert '"record":' in client.calls[0]["user"]


@pytest.mark.parametrize("extra_first", [False, True])
def test_two_base_missions_keep_the_pool_one_without_asking_again(extra_first):
    pool, extra = ("사진", "간판 한 장"), ("기록", "한 줄")
    ms = [extra, pool] if extra_first else [pool, extra]
    client = FakeLLMClient(responses=[reply((1, ["백제", "왕릉"], ms))])
    out = run([step(missions=[photo()])], client, party=1)
    assert [m.type for m in out[0].missions] == ["사진"] and len(client.calls) == 1


def test_two_base_missions_without_pool_material_are_still_requested_again():
    two = (1, ["백제", "왕릉"], [("사진", "한 장"), ("기록", "한 줄")])
    client = FakeLLMClient(responses=[reply(two), reply(GOOD)])
    assert len(run([step()], client)) == 1 and len(client.calls) == 2


def test_prompt_v4_tag_rules_are_the_same_as_v3():
    def tag_parts(name):
        system, _ = tags_mod.load_templates(name)
        rules_part = system[system.index("### 태그 규칙") : system.index("### 미션 규칙")]
        return rules_part, system[system.index("### 출력 형식") :]

    assert tag_parts("tags_missions.v3.md") == tag_parts(tags_mod.PROMPT_FILE)


def test_same_english_translation_of_two_pool_games_is_swapped():
    steps = [
        step(seq=i, missions=[MissionMaterial(type="게임", prompt_material=f"놀이 {i}")]) for i in (1, 2)
    ]
    ms = [("기록", "one line"), ("게임", "Play a game")]
    answer = reply((1, ["old", "stone"], ms), (2, ["calm", "water"], ms))
    out = run(steps, FakeLLMClient(responses=[answer]), lang="en")
    games = [m.prompt for t in out for m in t.missions if m.type == "게임"]
    assert games[0] == "Play a game" and games[1] != games[0]


def test_two_base_missions_with_no_pool_side_one_are_requested_again():
    both = (1, ["백제", "왕릉"], [("기록", "한 줄"), ("찾기", "문 찾기")])
    fixed = (1, ["백제", "왕릉"], [("사진", "간판 한 장")])
    client = FakeLLMClient(responses=[reply(both), reply(fixed)])
    out = run([step(missions=[photo()])], client, party=1)
    assert [m.type for m in out[0].missions] == ["사진"] and len(client.calls) == 2


def test_pool_record_text_is_not_repeated_by_templates_or_other_places():
    text = "지금 들리는 소리 세 가지 적기"
    pool = [MissionMaterial(type="기록", prompt_material=text)]
    steps = [
        step(seq=1, cats=("쉼·힐링",)),
        step(seq=2, cats=("쉼·힐링",), missions=pool),
        step(seq=3, cats=("쉼·힐링",), missions=pool),
    ]
    records = tags_mod.plan_records(steps, "ko", {})
    assert records[2] is None
    assert text not in (records[1], records[3]) and records[1] != records[3]
