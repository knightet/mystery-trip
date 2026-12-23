"""단계별 키워드 태그·미션 (prompts/tags_missions.v4.md, tags-missions 스킬, A6).

서버(app/services/step_content.py)가 부르는 함수는 하나다:

    make_tags_missions(steps: list[StepMaterial], party: int, lang: str = "ko",
                       forbidden: dict[int, list[str]] | None = None) -> list[StepTagsMissions]

- steps: 방문 순서의 StepMaterial. party: 전체 인원 수. lang: "ko"(기본) 또는 "en" — 한 언어로만 만든다.
- forbidden: 선택. {seq: 그 단계 장소의 금지어(이름·별칭 등)}. 있으면 태그 검사에 쓴다.
  없으면 지역 이름과 "○○역·터미널·정류장" 꼴만 검사한다.
- 돌려주는 값: StepTagsMissions 목록 (seq 오름차순). 문제가 끝내 안 풀린 단계는 목록에서 뺀다.
  빠진 단계는 서버가 템플릿으로 채운다. 예외는 밖으로 내지 않는다 (실패하면 빈 목록).
- Mission은 agent_io 계약 그대로(mission_id uuid, type, prompt, skippable). 정답 칸은 없다:
  서버가 그 장소의 확인된 퀴즈가 딱 하나일 때만 정답을 붙이므로, 여기서도 그때만 퀴즈를 낸다.

흐름: 코스 전체를 LLM 호출 1번으로 처리 → 코드 검사(금지어·퀴즈 조건·게임 조건·언어·정답 노출)
→ 문제 있는 단계만 이유를 붙여 다시 요청 (최대 regen_max번). 모든 호출은 마감 안에 끝난다.
추모 장소·무덤(is_quiet_place)은 조용한 미션 1개만 낸다: 게임 재료·게임 템플릿을 LLM에 주지 않고,
그래도 게임이 오면 다시 묻지 않고 코드가 뺀다.
게임은 코드가 정한다 (plan_games): 코스에 많아야 MAX_GAMES개, 서로 다른 것. LLM이 쓴 게임 문장은 버리고
정해 둔 문장을 붙인다. 장소 풀에 기록 재료가 없는 기록 미션도 장소마다 다른 템플릿 문장으로 바꾼다
(plan_records).
장소 풀 미션이 있는 곳에 기본 미션이 2개 이상 오면 다시 묻지 않고 풀 미션 쪽 하나만 남긴다.
LLM이 만든 퀴즈 정답은 쓰지 않는다. 정답은 장소 풀 재료의 값이고, 이 모듈은 LLM에 정답을 보내지도 않는다.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from agent_io import Mission, MissionMaterial, StepMaterial, StepTagsMissions
from pydantic import BaseModel, ConfigDict

from app.agent.card_text import (
    _HANGUL,
    REGION_NAMES_EN,
    REGION_NAMES_KO,
    Banned,
    find_banned,
    name_tokens,
    terminal_names,
)
from app.agent.llm import LLMClient, LLMError, complete_json
from app.agent.prompt import fill, load_templates, unresolved_names
from app.config import load, rules

log = logging.getLogger(__name__)

PROMPT_FILE = "tags_missions.v4.md"
PROMPT_VERSION = "v4"

# 숫자는 rules.json에만 있다. 여기에는 읽을 키 이름만 둔다.
TAGS_LIMIT_KEYS = (
    "tag_count",  # 장소마다 목표 개수
    "tag_max",  # 이보다 많으면 다시 요청
    "tag_min",  # 이보다 적으면 다시 요청 (재료와 이야기가 둘 다 비면 1개도 받는다)
    "tag_len_ko",  # 태그 한 개의 최대 글자 수 (ko). 넘으면 그 단계만 다시 요청
    "tag_len_en",  # 같은 값 (en)
    "tags_regen_max",  # 문제 있는 단계를 다시 요청하는 횟수
    "tags_deadline_margin_sec",  # tags_timeout_sec 앞에 남겨 둘 여유 (서버가 결과를 버리지 않게)
    "tags_min_call_sec",  # 호출 한 번에 줄 수 있는 최소 시간. 이보다 적으면 다시 부르지 않는다
)

GAME_TYPE = "게임"
QUIZ_TYPE = "퀴즈"
MISSION_TYPES = ("사진", "찾기", "퀴즈", "구매·체험", "기록", "게임")

RECORD_TYPE = "기록"

# 카테고리별 기본 미션 템플릿 (기획서 4-4). 재료의 missions가 없을 때만 쓰인다.
# "en"은 코드가 기록 문장을 직접 붙일 때 쓴다 (LLM에는 보내지 않는다).
CATEGORY_TEMPLATES: dict[str, list[dict[str, str]]] = {
    "역사·유산": [
        {"type": "사진", "template": "건물·문·탑이 나오게 한 장"},
        {"type": "기록", "template": "가장 오래돼 보이는 것을 한 줄로 적기",
         "en": "Write down the oldest-looking thing you can see."},
    ],
    "전시·예술": [{"type": "기록", "template": "마음에 드는 작품 제목 적기",
               "en": "Write down the title of a work you like."}],
    "자연·풍경": [{"type": "사진", "template": "가장 마음에 드는 풍경 한 장"}],
    "쉼·힐링": [{"type": "기록", "template": "지금 들리는 소리 세 가지 적기",
              "en": "Write down three sounds you can hear right now."}],
    "액티비티": [{"type": "기록", "template": "여기서 가장 눈길이 간 것과 그 이유를 한 줄로 적기",
              "en": "Write one line about what caught your eye most here, and why."}],
    "맛집·카페": [{"type": "사진", "template": "고른 음식 한 장"}],
}
# 카테고리 템플릿이 이미 쓰였거나 없을 때 차례로 쓰는 기록 문장
RECORD_TEMPLATES: list[dict[str, str]] = [
    {"ko": "눈에 보이는 색 세 가지 적기", "en": "Write down three colors you can see."},
    {"ko": "이곳의 느낌을 낱말 세 개로 적기", "en": "Describe the feel of this place in three words."},
    {"ko": "지금 들리는 소리 세 가지 적기", "en": "Write down three sounds you can hear right now."},
    {"ko": "눈에 띄는 모양 하나를 골라 어떻게 생겼는지 적기",
     "en": "Pick one shape that stands out and describe what it looks like."},
    {"ko": "이곳에 어울리는 제목을 직접 지어 적기", "en": "Invent a title for this place and write it down."},
    {"ko": "여기서 처음 본 것 하나를 적기", "en": "Write down one thing you saw here for the first time."},
    {"ko": "지금 나는 냄새나 공기의 느낌 적기", "en": "Describe the smell or the air around you right now."},
    {"ko": "오늘의 나에게 남기고 싶은 한마디 적기", "en": "Write a short note to yourself about today."},
]
# 추모 장소·무덤에 주는 템플릿. 장난스러운 포즈·큰 소리·겨루기·"재미있었던 것"이 없다.
QUIET_TEMPLATES = [
    {"type": "사진", "template": "기념물이나 풍경을 조용히 한 장 (사람 얼굴 없이)"},
    {"type": "기록", "template": "10분 머물며 떠오른 생각을 한 줄로 적기",
     "en": "Stay quietly for a while and write one line about what came to mind."},
]
QUIET_RECORD_TEMPLATES: list[dict[str, str]] = [
    {"ko": QUIET_TEMPLATES[1]["template"], "en": QUIET_TEMPLATES[1]["en"]},
    {"ko": "기억해 두고 싶은 이름이나 날짜 하나를 적기", "en": "Write down a name or date to remember."},
    {"ko": "가장 오래 눈이 머문 것 하나를 적기", "en": "Write down what your eyes rested on longest."},
    {"ko": "이곳을 떠나며 남기고 싶은 한마디 적기", "en": "Write a few words you want to leave as you go."},
]
# 뜻이 분명한 낱말만 쓴다. "묘" 한 글자는 다른 말에 걸려서 쓰지 않는다.
# 이름·태그 재료에서 찾는 낱말. 왕릉·고분·무덤·의총은 이야기 글에 "근처 무령왕릉" 꼴로
# 스치듯 나오므로 이야기에서는 찾지 않는다.
QUIET_NAME_WORDS = ("추모", "희생", "학살", "순교", "현충", "왕릉", "고분", "무덤", "의총", "위령")
QUIET_STORY_WORDS = ("추모", "희생", "학살", "순교", "현충", "위령")
# 게임: 어디서나 안전하게, 준비물 없이, 5분 안에, 조용한 실내에서도. 다음 장소를 맞히게 하지 않는다.
GAME_TEMPLATES: list[dict[str, str]] = [
    {"ko": "색 하나를 정하고, 1분 동안 눈으로 그 색을 더 많이 찾은 사람이 이기기",
     "en": "Pick a color. Whoever spots more things in that color within one minute wins."},
    {"ko": "한 사람이 눈앞의 물건 하나를 마음속으로 고르면, 다른 사람이 예/아니오 질문 다섯 번 안에 맞히기",
     "en": "One secretly picks something in sight; the other gets five yes-or-no questions to guess it."},
    {"ko": "한곳을 10초 동안 함께 본 뒤 눈을 돌리고, 본 것을 번갈아 말하기. 먼저 막히면 지기",
     "en": "Look at one spot together for ten seconds, look away, then take turns naming what you saw. "
           "First to get stuck loses."},
    {"ko": "주변에서 동그란 것을 번갈아 하나씩 조용히 가리키기. 먼저 못 찾으면 지기",
     "en": "Take turns quietly pointing out round things. Whoever can't find another one loses."},
    {"ko": "같은 것 하나를 보고 각자 제목을 지은 뒤, 동시에 말해 보기",
     "en": "Look at the same thing, each make up a title for it, then say your titles at the same time."},
    {"ko": "지금 이곳의 분위기를 각자 한 단어로 정하고 동시에 말하기. 비슷하면 둘 다 성공",
     "en": "Each pick one word for the mood here and say it together. Close words mean you both win."},
    {"ko": "보이는 것의 이름으로 작은 목소리로 끝말잇기. 다섯 번 이어지면 성공",
     "en": "Play a quiet word chain with things you can see: each word starts with the last letter "
           "of the one before. Reach five to win."},
    {"ko": "각자 가장 마음에 드는 것 하나를 고른 뒤, 상대가 고른 것을 한 번에 맞혀 보기",
     "en": "Each choose your favorite thing in sight, then try to guess the other's choice in one go."},
    {"ko": "가위바위보에서 이긴 사람이 눈앞의 것 하나를 고르면, 진 사람이 그것의 좋은 점 세 가지 말하기",
     "en": "Play rock-paper-scissors. The winner picks something in sight and the loser names "
           "three good things about it."},
]
MAX_GAMES = 2  # 한 코스의 게임 미션 수


def tags_limits() -> dict[str, float]:
    r = rules()
    return {k: float(r[k]) for k in TAGS_LIMIT_KEYS}


# ---------- LLM 답 모양 (agent_io 계약이 아니라 이 프롬프트의 출력 형식) ----------


class _LLMMission(BaseModel):
    model_config = ConfigDict(extra="ignore")

    type: str
    prompt: str


class _LLMStep(BaseModel):
    model_config = ConfigDict(extra="ignore")

    seq: int
    tags: list[str]
    missions: list[_LLMMission]


class TagsMissionsOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")

    steps: list[_LLMStep]


# ---------- 재료 정리 ----------


_SOURCE_TAG = re.compile(r"\s*\[출처[^\]]*\]")  # 재료 문장 끝의 "[출처: URL]"
_PAREN = re.compile(r"[(（\[]([^)）\]]*)[)）\]]")
MIN_ANSWER_CHARS = 2  # 이보다 짧은 정답("1" 같은)은 문장 속 우연한 일치가 많아 노출 검사에서 뺀다


def _norm_answer(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def material_text(text: str) -> str:
    """재료 문장에서 [출처: ...]를 뗀 글. 사용자에게 보이는 미션 문장은 이걸로 만든다."""
    return _SOURCE_TAG.sub("", text).strip()


def answer_forms(answer: str) -> set[str]:
    """정답 한 줄이 문장에 드러나는 꼴들 (공백·기호 뺀 소문자). '고암(顧菴)' → 고암, 顧菴, 고암顧菴.

    쉼표로 나뉜 정답은 각각 따로 본다. 서버 is_correct가 괄호 앞뒤를 따로 비교하는 것과 같다.
    """
    forms: set[str] = set()
    for part in answer.split(","):
        outside = _PAREN.sub(" ", part)
        forms |= {_norm_answer(part), _norm_answer(outside), *(_norm_answer(i) for i in _PAREN.findall(part))}
    return {f for f in forms if len(f) >= MIN_ANSWER_CHARS}


def verified_quizzes(step: StepMaterial) -> list[MissionMaterial]:
    """정답이 확인된 퀴즈. 서버가 정답을 붙이는 조건과 같다."""
    return [m for m in step.missions if m.type == QUIZ_TYPE and m.answer_verified and m.answer]


def quiz_text(step: StepMaterial, lang: str = "ko") -> str | None:
    """이 단계에서 낼 퀴즈 문장(재료 질문 그대로). 낼 수 없으면 None.

    - 확인된 퀴즈가 정확히 1개일 때만 (서버가 그때만 정답을 붙인다)
    - ko만: 재료와 정답이 한국어라 en에는 퀴즈를 내지 않는다
    - 재료 문장에 정답이 이미 들어 있으면 내지 않는다
    """
    quizzes = verified_quizzes(step)
    if lang != "ko" or len(quizzes) != 1:
        return None
    text = material_text(quizzes[0].prompt_material)
    flat = _norm_answer(text)
    if not text or any(f in flat for f in answer_forms(quizzes[0].answer or "")):
        return None
    return text


def quiz_allowed(step: StepMaterial, lang: str = "ko") -> bool:
    return quiz_text(step, lang) is not None


def photo_text(step: StepMaterial) -> str | None:
    """사진 재료가 정확히 1개면 그 문장(출처 뗀 것). 아니면 None."""
    photos = [m for m in step.missions if m.type == "사진"]
    return material_text(photos[0].prompt_material) if len(photos) == 1 else None


def is_quiet_place(step: StepMaterial, names: list[str] | None = None) -> bool:
    """추모 장소·무덤인가. StepMaterial에는 이름이 없어서
    forbidden[seq]의 이름(names), tag_material, story에서 낱말로 찾는다."""
    if any("평화공원" in n for n in names or []):  # 학살·희생을 기리는 곳이 많다. 이름에서만 본다
        return True
    head = " ".join([*(names or []), step.tag_material or ""])
    return any(w in head for w in QUIET_NAME_WORDS) or any(w in (step.story or "") for w in QUIET_STORY_WORDS)


def _norm(text: str) -> str:
    return "".join(text.split()).lower()


@dataclass(frozen=True)
class _Game:
    text: str  # 템플릿 문장, 또는 장소 풀의 게임 재료
    from_pool: bool
    backup: str = ""  # en인데 LLM이 풀 게임을 옮겨 주지 않았을 때 쓰는 템플릿


def _pool_text(step: StepMaterial, type_: str) -> str | None:
    return next((material_text(m.prompt_material) for m in step.missions if m.type == type_), None)


def plan_games(
    steps: list[StepMaterial], party: int, lang: str, quiet: Mapping[int, bool]
) -> dict[int, _Game]:
    """게임을 낼 단계와 그 게임. 추모 장소와 1명 여행에는 없다.

    장소 풀에 게임 재료가 있는 단계를 먼저, 모자라면 코스에 고르게 나눠 고른다.
    템플릿은 코스(place_id)에 따라 시작 위치를 바꿔 코스 안에서 서로 다르게 고른다.
    """
    eligible = [s for s in steps if party >= 2 and not quiet.get(s.seq)]
    pool = [s for s in eligible if _pool_text(s, GAME_TYPE)][:MAX_GAMES]
    rest = [s for s in eligible if s not in pool]
    need = min(MAX_GAMES - len(pool), len(rest))
    chosen = sorted(pool + [rest[i * len(rest) // need] for i in range(need)], key=lambda s: s.seq)

    digest = hashlib.sha256("|".join(s.place_id for s in steps).encode()).digest()
    offset = int.from_bytes(digest[:4], "big")
    games: dict[int, _Game] = {}
    used: set[str] = set()
    for step in chosen:
        text = _pool_text(step, GAME_TYPE)
        from_pool = text is not None and _norm(text) not in used
        while _norm(spare := GAME_TEMPLATES[offset % len(GAME_TEMPLATES)][lang]) in used:
            offset += 1
        offset += 1
        text = text if from_pool else spare
        used |= {_norm(text), _norm(spare)}
        games[step.seq] = _Game(text=text, from_pool=from_pool, backup=spare)
    return games


def plan_records(
    steps: list[StepMaterial], lang: str, quiet: Mapping[int, bool]
) -> dict[int, str | None]:
    """단계마다 코드가 붙일 서로 다른 기록 문장. 카테고리 템플릿이 아직 안 쓰였으면 그것부터.

    None은 장소 풀의 기록 재료를 쓰는 단계다. 앞 단계와 같은 재료면 None이 아니라 템플릿을 준다.
    """
    records: dict[int, str | None] = {}
    used: set[str] = set()
    pooled: set[str] = set()
    for step in steps:  # 풀 재료를 먼저 모아 템플릿이 같은 문장을 고르지 않게 한다
        text = _pool_text(step, RECORD_TYPE)
        if text is not None and _norm(text) not in pooled:
            pooled.add(_norm(text))
            records[step.seq] = None
            used.add(text)
    for step in steps:
        if step.seq in records:
            continue
        if quiet.get(step.seq):
            options = QUIET_RECORD_TEMPLATES
        else:
            own = [
                {"ko": t["template"], "en": t["en"]}
                for c in step.categories[:1]
                for t in CATEGORY_TEMPLATES.get(c, [])
                if t["type"] == RECORD_TYPE
            ]
            options = own + RECORD_TEMPLATES
        text = next((o[lang] for o in options if o[lang] not in used), options[0][lang])
        used.add(text)
        records[step.seq] = text
    return records


def _with_planned(
    got: _LLMStep,
    step: StepMaterial,
    lang: str,
    game: _Game | None,
    record: str | None,
    used_games: set[str],
) -> _LLMStep:
    """LLM 답의 게임·기록 문장을 코드가 정한 것으로 바꾸고, 겹쳐 온 기본 미션은 하나만 남긴다."""
    base = [m for m in got.missions if m.type != GAME_TYPE]
    pool = {m.type for m in step.missions if m.type not in (GAME_TYPE, QUIZ_TYPE)}
    if quiz_allowed(step, lang):
        pool.add(QUIZ_TYPE)
    pooled = [m for m in base if m.type in pool]
    if len(base) > 1 and pooled:  # 풀 쪽 미션이 없으면 그대로 두어 check_step이 다시 묻게 한다
        base = pooled[:1]
    missions = []
    for m in base:
        if m.type == RECORD_TYPE and record is not None:
            m = _LLMMission(type=RECORD_TYPE, prompt=record)
        missions.append(m)
    if game is not None:
        text = game.text
        if game.from_pool and lang == "en":  # 재료는 한국어라 LLM이 옮긴 글을 쓴다
            said = next((m.prompt.strip() for m in got.missions if m.type == GAME_TYPE), "")
            ok = said and not _HANGUL.search(said) and _norm(said) not in used_games
            text = said if ok else game.backup
        missions.append(_LLMMission(type=GAME_TYPE, prompt=text))
    return got.model_copy(update={"missions": missions})


def _step_for_llm(
    step: StepMaterial,
    party: int,
    lang: str,
    quiet: bool = False,
    game: _Game | None = None,
    record: str | None = None,
) -> dict[str, Any]:
    """LLM에 보낼 한 단계. 정답·place_id는 보내지 않는다. 쓰면 안 되는 미션 재료는 뺀다."""
    quiz = quiz_text(step, lang)
    missions = []
    for m in step.missions:
        if m.type == QUIZ_TYPE:
            if quiz is None or material_text(m.prompt_material) != quiz:
                continue
        if m.type == GAME_TYPE and (game is None or not game.from_pool):
            continue
        missions.append({"type": m.type, "prompt_material": material_text(m.prompt_material)})
    row: dict[str, Any] = {"seq": step.seq, "categories": step.categories, "quiz_allowed": quiz is not None}
    if quiet:
        row["quiet"] = True
    if step.tag_material:
        row["tag_material"] = step.tag_material
    if step.story:
        row["story"] = step.story
    row["missions"] = missions
    if game is not None:
        row["game"] = game.text
    # 풀 미션이 있는 곳에 주면 LLM이 기본 미션을 하나 더 쓴다
    if record is not None and all(m["type"] == GAME_TYPE for m in missions):
        row["record"] = record
    return row


def _templates_for(steps: list[StepMaterial], quiet: Mapping[int, bool] | None = None) -> dict[str, Any]:
    """quiet 단계는 카테고리 템플릿을 받지 않고 QUIET_TEMPLATES만 받는다. 게임은 단계의 game 칸으로 준다."""
    quiet = quiet or {}
    loud = [s for s in steps if not quiet.get(s.seq)]
    cats = {c for s in loud for c in s.categories}
    rows = {c: CATEGORY_TEMPLATES[c] for c in CATEGORY_TEMPLATES if c in cats}
    if len(loud) < len(steps):
        rows["quiet"] = QUIET_TEMPLATES
    return {k: [{"type": r["type"], "template": r["template"]} for r in v] for k, v in rows.items()}


def _dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


# ---------- 금지어 ----------


def _base_banned() -> tuple[frozenset[str], frozenset[str]]:
    """(지역 이름 조각, 터미널·정류장 이름 조각). 공백 뺀 소문자."""
    regions: set[str] = set()
    for n in (*REGION_NAMES_KO, *REGION_NAMES_EN):
        regions |= name_tokens(n)
    for r in load("regions.json")["regions"]:
        for n in (r.get("name_ko"), r.get("name_en")):
            if n:
                regions |= name_tokens(n)
    stations: set[str] = set()
    for n in terminal_names():
        stations |= name_tokens(n)
    return frozenset(regions), frozenset(stations)


def _banned_for(words: list[str] | None, base: tuple[frozenset[str], frozenset[str]]) -> Banned:
    places: set[str] = set()
    for w in words or []:
        places |= name_tokens(w)
    return Banned(places=frozenset(places), regions=base[0], stations=base[1])


def _forbidden_text(steps: list[StepMaterial], forbidden: Mapping[int, list[str]] | None) -> str:
    regions = ", ".join((*REGION_NAMES_KO, *REGION_NAMES_EN))
    lines = [f"모든 단계 공통: 지역 이름({regions}), ○○역·○○터미널·○○정류장"]
    for s in steps:
        words = [w for w in (forbidden or {}).get(s.seq, []) if w]
        if words:
            lines.append(f"seq {s.seq}: {', '.join(words)}")
    return "\n".join(lines)


# ---------- 코드 검사 ----------


def check_step(
    got: _LLMStep,
    step: StepMaterial,
    lang: str,
    banned: Banned,
    lim: dict[str, float],
) -> tuple[list[str], list[str]]:
    """(정리한 태그, 문제 목록). 태그의 # 기호와 중복은 조용히 정리한다. 게임은 _with_planned가 정한다."""
    problems: list[str] = []
    tags = list(dict.fromkeys(t.strip().lstrip("#").strip() for t in got.tags))
    tags = [t for t in tags if t]
    where = f"seq {step.seq}"
    if not tags:
        problems.append(f"{where}: 태그가 비어 있다")
    elif len(tags) < int(lim["tag_min"]) and (step.tag_material or step.story):
        problems.append(f"{where}: 태그가 {len(tags)}개다 (최소 {int(lim['tag_min'])}개)")
    if len(tags) > int(lim["tag_max"]):
        problems.append(f"{where}: 태그가 {len(tags)}개다 ({int(lim['tag_count'])}개 안팎으로)")
    max_len = int(lim["tag_len_en" if lang == "en" else "tag_len_ko"])
    for t in tags:
        if len(t) > max_len:
            problems.append(f"{where}: 태그 '{t}'가 {len(t)}자다 ({max_len}자 이하로 짧게)")
        hits = find_banned(t, banned)
        if hits:
            problems.append(f"{where}: 태그 '{t}'에 쓰면 안 되는 이름이 있다: {', '.join(hits)} (다른 말로)")
        if lang == "en" and _HANGUL.search(t):
            problems.append(f"{where}: 태그 '{t}'에 한글이 섞여 있다 (영어로만)")

    base = [m for m in got.missions if m.type != GAME_TYPE]
    if len(base) != 1:
        problems.append(f"{where}: 게임이 아닌 기본 미션은 정확히 1개여야 한다 (지금 {len(base)}개)")
    allowed = quiz_allowed(step, lang)
    for m in got.missions:
        if m.type not in MISSION_TYPES:
            problems.append(f"{where}: 미션 종류 '{m.type}'는 쓸 수 없다 ({', '.join(MISSION_TYPES)} 중에서)")
        if not m.prompt.strip():
            problems.append(f"{where}: 미션 문장이 비어 있다")
        if m.type == QUIZ_TYPE and not allowed:
            problems.append(f"{where}: 이 장소는 퀴즈를 낼 수 없다 (quiz_allowed=false). 다른 종류로")
        if lang == "en" and _HANGUL.search(m.prompt):
            problems.append(f"{where}: 미션 문장에 한글이 섞여 있다 (영어로만)")
    return tags, problems


# ---------- 만들기 ----------


def _prompt_for(m: _LLMMission, step: StepMaterial, lang: str) -> str:
    """미션 문장. 퀴즈는 언제나 재료 질문 그대로(뜻이 바뀌면 정답과 안 맞는다).
    사진은 재료가 1개일 때 ko면 재료 문장 그대로, en이면 LLM이 옮긴 글."""
    if m.type == QUIZ_TYPE and (q := quiz_text(step, lang)):
        return q
    if m.type == "사진" and lang == "ko" and (ph := photo_text(step)):
        return ph
    return m.prompt.strip()


def _mission(m: _LLMMission, step: StepMaterial, lang: str) -> Mission:
    # type은 check_step이 MISSION_TYPES 안인지 이미 확인했다
    return Mission(
        mission_id=str(uuid.uuid4()),
        type=m.type,  # type: ignore[arg-type]
        prompt=_prompt_for(m, step, lang),
        skippable=True,
    )


@dataclass
class _Run:
    done: dict[int, StepTagsMissions] = field(default_factory=dict)
    calls: int = 0


def _call_timeout(
    deadline: float | None, first: bool, per_request: int, lim: dict[str, float]
) -> float | None:
    """이번 호출 한 번에 줄 시간. 없으면(None) 마감이 없다. 모자라면 -1.

    complete_json은 네트워크 오류를 per_request - 1번 더 부르므로, 호출마다 남은 시간을 per_request로 나눠
    재시도까지 다 써도 마감을 넘지 않게 한다. 첫 호출도 같은 식이라 사실상 가장 넉넉하게 받는다.
    """
    if deadline is None:
        return None
    budget = deadline - time.monotonic() - lim["tags_deadline_margin_sec"]
    timeout = budget / per_request
    if timeout < lim["tags_min_call_sec"] and not first:
        return -1.0
    return max(timeout, 0.1)


def make_tags_missions(
    steps: list[StepMaterial],
    party: int,
    lang: str = "ko",
    forbidden: Mapping[int, list[str]] | None = None,
    *,
    client: LLMClient | None = None,
    timeout_sec: float | None = None,
) -> list[StepTagsMissions]:
    """단계마다 태그와 미션을 만든다. 모듈 머리말의 설명을 본다. 예외는 밖으로 내지 않는다.

    client·timeout_sec은 테스트용이다. timeout_sec이 없으면 rules.json tags_timeout_sec을 쓴다.
    """
    try:
        return _make(steps, party, lang, forbidden, client, timeout_sec)
    except Exception as e:  # 서버는 빈 결과를 받아도 템플릿으로 채운다
        log.warning("태그·미션 만들기 오류, 서버 템플릿에 맡긴다: %s", e)
        return []


def _make(
    steps: list[StepMaterial],
    party: int,
    lang: str,
    forbidden: Mapping[int, list[str]] | None,
    client: LLMClient | None,
    timeout_sec: float | None,
) -> list[StepTagsMissions]:
    if not steps:
        return []
    start = time.monotonic()
    total = float(timeout_sec if timeout_sec is not None else rules()["tags_timeout_sec"])
    deadline = start + total
    lim = tags_limits()
    per_request = 1 + int(rules()["llm_transport_retries"])
    base = _base_banned()
    banned = {s.seq: _banned_for((forbidden or {}).get(s.seq), base) for s in steps}
    quiet = {s.seq: is_quiet_place(s, (forbidden or {}).get(s.seq)) for s in steps}
    by_seq = {s.seq: s for s in steps}

    games = plan_games(steps, party, lang, quiet)
    records = plan_records(steps, lang, quiet)

    system_tpl, user_tpl = load_templates(PROMPT_FILE)
    run = _Run()
    pending = [s.seq for s in steps]
    notes: dict[int, list[str]] = {}

    for round_no in range(1 + int(lim["tags_regen_max"])):
        if not pending:
            break
        timeout = _call_timeout(deadline, round_no == 0, per_request, lim)
        if timeout is not None and timeout < 0:
            break
        todo = [by_seq[q] for q in pending]
        values = {
            "tag_count": str(int(lim["tag_count"])),
            "tag_max_len": str(int(lim["tag_len_en" if lang == "en" else "tag_len_ko"])),
            "lang": lang,
            "party_total": str(party),
            "templates_json": _dumps(_templates_for(todo, quiet)),
            "steps_json": _dumps(
                [
                    _step_for_llm(s, party, lang, quiet[s.seq], games.get(s.seq), records[s.seq])
                    for s in todo
                ]
            ),
            "forbidden_words": _forbidden_text(todo, forbidden),
        }
        system, user = fill(system_tpl, values), fill(user_tpl, values)
        left = unresolved_names(system, user)
        if left:  # 채우지 못한 자리가 있으면 지어내지 않고 서버 템플릿에 맡긴다
            log.warning("태그·미션 프롬프트 자리를 채우지 못했다: %s", ", ".join(left))
            return []
        if notes:
            lines = "\n".join(f"- {p}" for q in pending for p in notes.get(q, []))
            head = "[이전 답의 문제 — 이 장소들만 고쳐서 같은 형식의 JSON으로만 다시 답하라]"
            user = f"{user}\n\n{head}\n{lines}"

        out = complete_json(system, user, TagsMissionsOutput, client=client, timeout_sec=timeout)
        run.calls += 1
        if isinstance(out, LLMError):
            log.warning("태그·미션 LLM 실패(%s): %s", out.kind, out.message)
            if out.kind in ("config", "transport"):  # 다시 물어도 소용없다
                break
            notes = {q: [f"답이 형식에 맞지 않았다: {out.message}"] for q in pending}
            continue

        got_by_seq: dict[int, _LLMStep] = {}
        for g in out.steps:
            got_by_seq.setdefault(g.seq, g)
        notes = {}
        for seq in pending:
            step = by_seq[seq]
            got = got_by_seq.get(seq)
            if got is None:
                notes[seq] = [f"seq {seq}: 이 장소의 답이 없다"]
                continue
            used_games = {
                _norm(m.prompt) for d in run.done.values() for m in d.missions if m.type == GAME_TYPE
            }
            got = _with_planned(got, step, lang, games.get(seq), records[seq], used_games)
            tags, problems = check_step(got, step, lang, banned[seq], lim)
            if problems:
                notes[seq] = problems
                continue
            run.done[seq] = StepTagsMissions(
                seq=seq,
                tags=tags,
                missions=[_mission(m, step, lang) for m in got.missions],
            )
        pending = [q for q in pending if q not in run.done]

    if pending:
        log.info("태그·미션을 못 만든 단계 %s는 서버 템플릿에 맡긴다", pending)
    return [run.done[q] for q in sorted(run.done)]
