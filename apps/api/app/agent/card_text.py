"""코스 카드 제목·한 줄 소개 (prompts/card_text.v2.md).

- 검증을 통과한 코스 3개가 다 모인 뒤 LLM을 한 번 불러 3장의 글을 같이 만든다.
- 코드 검사(LLM이 아니라 코드): JSON 형식·cards 길이·index, 금지어(장소 이름·별칭·지역·정류장·역), 길이.
  실패하면 이유를 붙여 최대 copy_max_retries번 다시 부르고, 그래도 안 되거나 시간이 없으면 템플릿 글.
- 카드 글이 실패해도 코스 생성은 실패하지 않는다 (make_card_copies는 예외를 밖으로 내지 않는다).
- 계약 CourseCard에는 summary 칸이 없다. title은 PlanDraft.title에, summary는 GenerationLog에만 남긴다.
- LLM에 보내는 코스 정보에는 place_id·지역을 넣지 않는다. 코스 고르기가 붙인 제목(plan.title)도
  넣지 않는다 (분위기 말 제목을 따라 쓰게 된다).
- 장소가 무엇인지는 공개 방식에 따라 다르게 준다. FULL: 장소 이름(화면에 다 보인다)과 종류,
  PARTIAL: 종류(흔한 시설 낱말, 카페·식당·먹을 곳)만, RANDOM: 아무것도 주지 않는다.
  PARTIAL은 지역이 보여서, 그 지역에 하나뿐인 시설이면 종류도 주지 않고 글에도 못 쓰게 한다 (lone_types).
  태그 재료(tag_material)는 그 장소만의 특징('천체투영관')이라 이름이 다 보이는 FULL에만 준다.
  어느 쪽이든 답에 장소 이름을 그대로 쓰면 금지어 검사에서 걸린다.
"""

from __future__ import annotations

import csv
import json
import logging
import random
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Literal

from agent_io import Candidate, GenerateRequest, PlanDraft
from pydantic import BaseModel, ConfigDict

from app.agent.llm import LLMClient, LLMError, complete_json
from app.agent.planner import food_category
from app.agent.prompt import APP_NAME, fill, load_templates, party_type, unresolved_names
from app.config import load, rules
from app.paths import DATA_DIR

log = logging.getLogger(__name__)

COPY_PROMPT_FILE = "card_text.v2.md"
COPY_PROMPT_VERSION = "v2"

# 글자 수·재시도 횟수·마감 여유 숫자는 rules.json에만 있다. 여기에는 읽을 키 이름만 둔다.
COPY_LIMIT_KEYS = (
    "title_max_chars",
    "summary_max_chars",
    "title_max_words",
    "summary_max_words",
    "copy_max_retries",
    "copy_deadline_margin_sec",  # 마감 앞에 남겨 둘 여유 (서버가 결과를 버리지 않게)
    "copy_min_call_sec",  # 호출 한 번에 줄 수 있는 최소 시간. 이보다 적으면 부르지 않는다
)

# 카드 글·태그에 쓰면 안 되는 지역 이름. regions.json의 name_ko/name_en을 먼저 읽고,
# 거기 아직 없는 지역(곧 추가될 지역 포함)은 보충 목록으로만 더한다 (중복은 뺀다).
# 모든 공개 방식에서 쓰지 않는다. tags.py도 이 이름을 가져다 쓴다.
_EXTRA_REGIONS = (  # (한글, 영어 로마자)
    ("논산", "Nonsan"), ("금산", "Geumsan"), ("옥천", "Okcheon"),
    ("영동", "Yeongdong"), ("무주", "Muju"), ("김제", "Gimje"),
    ("천안", "Cheonan"), ("아산", "Asan"), ("보령", "Boryeong"),
)  # fmt: skip


def _region_names() -> tuple[tuple[str, ...], tuple[str, ...]]:
    ko: list[str] = []
    en: list[str] = []
    for r in load("regions.json")["regions"]:
        ko.append(r["name_ko"])
        if r.get("name_en"):
            en.append(r["name_en"])
    for k, e in _EXTRA_REGIONS:
        ko.append(k)
        en.append(e)
    return tuple(dict.fromkeys(ko)), tuple(dict.fromkeys(en))


REGION_NAMES_KO, REGION_NAMES_EN = _region_names()

TEMPLATE_KO_SUMMARY = "어디로 갈지는 도착해서 알게 돼요"
TEMPLATE_EN_SUMMARY = "You'll find out where you are when you arrive"
TEMPLATE_KO_TITLE = "{focus} 미스터리 코스"
TEMPLATE_EN_TITLE = "{focus} Mystery Trip"

# PARTIAL에도 알려 주는 시설 낱말: 검증완료 장소 이름(괄호 앞)이 이 낱말로 끝나는 곳이 3곳 이상
# (12/23 DB 기준).
# 흔해도 눈에 띄는 '출렁다리'(3곳)는 장소를 짐작하게 해서 뺐다. 장소가 늘면 다시 세어 고친다.
FACILITY_WORDS = (
    "박물관", "미술관", "기념관", "문학관", "과학관", "공원", "수목원", "향교", "서원", "전망대",
    "저수지", "계곡", "산성", "마을",
)  # fmt: skip
# 위 낱말의 영어 (영어 글에 하나뿐인 시설이 드러나는지 볼 때 쓴다)
FACILITY_WORDS_EN = {
    "박물관": "museum", "미술관": "art museum|art gallery|gallery", "기념관": "memorial hall|memorial",
    "문학관": "literature museum|literary museum", "과학관": "science museum|science cent(?:er|re)",
    "공원": "park", "수목원": "arboretum|botanical garden", "향교": "confucian school",
    "서원": "confucian academy", "전망대": "observatory|observation deck|lookout",
    "저수지": "reservoir", "계곡": "valley|gorge", "산성": "fortress", "마을": "village",
}  # fmt: skip
# 맛집·카페는 이름에 이 낱말이 있을 때만 카페·식당이라고 한다 (모르면 '먹을 곳')
CAFE_WORDS = ("카페", "커피", "찻집")
RESTAURANT_WORDS = (
    "식당", "갈비", "칼국수", "국밥", "해장국", "냉면", "막국수", "순대", "찜닭", "매운탕", "어탕",
    "추어탕", "삼계탕", "두부", "분식", "돌솥밥", "삼합", "시락국", "돈까스",
)  # fmt: skip
EAT_PLACE = "먹을 곳"

# 낱말로 쪼갤 때 뺄 흔한 시설·행위 말 (이름이 아니라 일반 명사라 글에 써도 된다). 태그·미션 검사가 쓰는 목록
GENERIC_WORDS = frozenset(
    {"전망대", "박물관", "미술관", "전시관", "천문대", "공원", "본점", "본관", "등산", "산책"}
)
# 카드 글 검사에서만 더 허용한다: AI에 종류로 알려 주는 낱말은 글에 써도 걸리면 안 된다
CARD_GENERIC_WORDS = GENERIC_WORDS | frozenset((*FACILITY_WORDS, *CAFE_WORDS, *RESTAURANT_WORDS))
# 제목의 문장 모양. 제목끼리 서로 볼 수 없어 코드가 seed와 지역으로 하나씩 고른다
TITLE_FORMS = {
    "ko": ("A하고 B하기", "B 전에 A", "A와 B가 있는 날", "A부터 B까지"),
    "en": ("A and B", "A before B", "A day of A and B", "From A to B"),
}

_PARENS = re.compile(r"\(.*?\)|\[.*?\]")
_SPLIT = re.compile(r"[()（）\[\]·・,，/]")
_NON_WORD = re.compile(r"[\W_]+")
# '역'으로 끝나지만 정류장이 아닌 일반 낱말 (○○지역 같은 합성어도 여기 걸려 통과한다)
NOT_STATION_WORDS = ("지역", "구역", "영역", "광역", "번역", "통역", "해역", "수역")
# 끝에 한글이 이어지면(역사·정류장 앞 등) 낱말의 일부라 건너뛰되, 조사가 붙은 꼴(서울역에서)은 잡는다
_STATION_KO = re.compile(r"[가-힣]{2,}(?:역|터미널|정류장)(?:(?![가-힣])|(?=[은는이가을를에의으로와과도서]))")
_STATION_EN = re.compile(r"\b[A-Za-z]+(?: [A-Za-z]+)? (?:Station|Terminal|Bus Stop)\b", re.IGNORECASE)
_HANGUL = re.compile(r"[가-힣]")
_SEASONS = {12: "겨울", 1: "겨울", 2: "겨울", 3: "봄", 4: "봄", 5: "봄",
            6: "여름", 7: "여름", 8: "여름", 9: "가을", 10: "가을", 11: "가을"}  # fmt: skip
_WEEKDAYS = "월화수목금토일"


def copy_limits() -> dict[str, int]:
    r = rules()
    return {k: int(r[k]) for k in COPY_LIMIT_KEYS}


# ---------- 금지어 ----------


def _norm(text: str) -> str:
    return _NON_WORD.sub("", text).lower()


def _variants(token: str) -> set[str]:
    """이름 조각의 별칭 꼴: '본관·본점' 뒷말을 뺀 꼴, '옛 ' 앞말을 뺀 꼴, '…청사'의 '사'를 뺀 꼴."""
    out = {token}
    cur = token.strip()
    for tail in ("본관", "본점"):
        if cur.endswith(tail):
            cur = cur[: -len(tail)].strip()
            out.add(cur)
    if cur.startswith("옛 "):
        cur = cur[2:].strip()
        out.add(cur)
    if cur.endswith("청사"):
        out.add(cur[:-1])
    return out


def name_tokens(name: str, generic: frozenset[str] = GENERIC_WORDS) -> set[str]:
    """장소 이름을 괄호·가운뎃점 기준으로 쪼갠 조각과 별칭 꼴 (공백 뺀 소문자, 2글자 이상).

    조각 안의 낱말(3글자 이상, generic에 든 말 제외)도 따로 넣는다: '보문산 등산' → '보문산'.
    """
    out: set[str] = set()
    for part in _SPLIT.split(name):
        part = part.strip()
        # 카드 검사: '생가·문학관'의 '문학관'처럼 나뉜 조각이 허용 낱말이면 뺀다 (전체 이름은 아래에서 막는다)
        if not part or (generic is not GENERIC_WORDS and part in generic):
            continue
        words = [w for w in part.split() if len(w) >= 3 and w not in generic]
        for piece in (part, *words):
            for v in _variants(piece):
                out.add(_norm(v))
    out.add(_norm(name))
    return {t for t in out if len(t) >= 2}


def terminal_names() -> list[str]:
    """data/terminals.csv의 터미널(정류장) 이름. 파일이 없으면 빈 목록."""
    path = DATA_DIR / "terminals.csv"
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return [n for row in csv.DictReader(f) if (n := (row.get("name") or "").strip())]


@dataclass(frozen=True)
class Banned:
    """금지어 모음. 모두 공백을 뺀 소문자. 장소 이름 조각은 places에 따로 둔다."""

    places: frozenset[str]
    regions: frozenset[str]
    stations: frozenset[str]

    @property
    def all(self) -> frozenset[str]:
        return self.places | self.regions | self.stations


def build_banned(candidates: list[Candidate]) -> Banned:
    places: set[str] = set()
    for c in candidates:
        places |= name_tokens(c.name, CARD_GENERIC_WORDS)
    regions = {_norm(n) for n in REGION_NAMES_KO} | {_norm(n) for n in REGION_NAMES_EN}
    for r in load("regions.json")["regions"]:
        regions |= {_norm(r["name_ko"]), _norm(r.get("name_en") or "")}
    regions |= {_norm(c.region) for c in candidates}
    stations: set[str] = set()
    for name in terminal_names():
        stations |= name_tokens(name)
    return Banned(
        places=frozenset(places),
        regions=frozenset(t for t in regions if len(t) >= 2),
        stations=frozenset(stations),
    )


def find_banned(text: str, banned: Banned) -> list[str]:
    """text에 든 금지어(공백 뺀 꼴)와 '○○역·터미널·정류장' 꼴 낱말."""
    flat = _norm(text)
    hits = sorted(t for t in banned.all if t in flat)
    for m in _STATION_KO.finditer(text):
        if not m.group(0).endswith(NOT_STATION_WORDS):
            hits.append(m.group(0))
    for m in _STATION_EN.finditer(text):
        hits.append(m.group(0))
    return list(dict.fromkeys(hits))


# ---------- LLM에 보낼 코스 정보 ----------


def _focus(stops: list[Candidate], limit: int = 2) -> list[str]:
    """stops의 카테고리에서 많이 나온 순(같으면 먼저 나온 순) 위로 limit개."""
    counts: dict[str, int] = {}
    for c in stops:
        for cat in c.categories:
            counts[cat] = counts.get(cat, 0) + 1
    return sorted(counts, key=lambda k: -counts[k])[:limit]  # sorted는 안정 정렬


def _clean_material(text: str | None, banned: Banned) -> str | None:
    """태그 재료를 ' | ' 조각으로 나눠, 금지어가 든 조각은 지우고 나머지만 보낸다."""
    if not text:
        return None
    kept = [s.strip() for s in text.split("|") if s.strip() and not find_banned(s, banned)]
    return " | ".join(kept) or None


def _shown_in_full(c: Candidate, banned: Banned) -> dict:
    """이름이 다 보이는 카드(FULL)에만 주는 것: 장소 이름과 그 장소만의 특징."""
    material = _clean_material(c.tag_material, banned)
    return {"name": c.name, **({"tag_material": material} if material else {})}


def place_type(c: Candidate) -> str | None:
    """장소 종류를 이름에서 뽑는다. 맛집·카페는 카페/식당/먹을 곳, 그 밖은 FACILITY_WORDS 또는 None."""
    if food_category() in c.categories:
        if any(w in c.name for w in CAFE_WORDS):
            return "카페"
        return "식당" if any(w in c.name for w in RESTAURANT_WORDS) else EAT_PLACE
    head = _PARENS.sub("", c.name).strip()
    return next((w for w in FACILITY_WORDS if head.endswith(w)), None)


def lone_types(candidates: list[Candidate]) -> frozenset[str]:
    """후보 중 한 곳뿐인 시설 종류. 지역이 보이는 카드에서는 '남원 + 미술관'만으로 어디인지 알게 된다."""
    counts = Counter((c.region, place_type(c)) for c in candidates)
    return frozenset(t for (_, t), n in counts.items() if n == 1 and t in FACILITY_WORDS)


def _lone_hits(text: str, lone: frozenset[str]) -> list[str]:
    """text에 든 하나뿐인 시설 종류 (한국어·영어)."""
    flat = _norm(text)
    hits = [t for t in lone if t in flat]
    for t in lone:
        hits += [m.group(0) for m in re.finditer(rf"\b(?:{FACILITY_WORDS_EN[t]})s?\b", text, re.IGNORECASE)]
    return sorted(set(hits))


def _is_quiet(c: Candidate) -> bool:
    """추모 장소·무덤 (tags.py와 같은 판정). 후보에는 이야기 글이 없어 이름·태그 재료만 본다."""
    from app.agent.tags import is_quiet_place  # tags가 이 모듈을 가져다 써서 여기서 부른다

    return is_quiet_place(SimpleNamespace(tag_material=c.tag_material, story=None), [c.name])


def plans_for_copy(
    plans: list[PlanDraft],
    candidates: list[Candidate],
    banned: Banned,
    *,
    reveal_mode: str,
    seed: int,
    lang: str = "ko",
) -> list[dict]:
    by_id = {c.place_id: c for c in candidates}
    lone = lone_types(candidates) if reveal_mode == "PARTIAL" else frozenset()
    out: list[dict] = []
    for i, plan in enumerate(plans):
        picks = [by_id[s.place_id] for s in plan.stops if s.place_id in by_id]
        stops = [
            {
                "categories": c.categories,
                "hidden_level": c.hidden_level,
                "indoor": c.indoor,
                **(_shown_in_full(c, banned) if reveal_mode == "FULL" else {}),
                **({"type": t} if reveal_mode != "RANDOM" and (t := place_type(c)) and t not in lone else {}),
            }
            for c in picks
        ]
        if reveal_mode == "RANDOM":  # 순서가 새어 나가지 않게 섞는다 (같은 seed면 같은 순서)
            random.Random(seed * 1000 + i).shuffle(stops)
        row: dict = {"index": i, "focus": _focus(picks), "stops": stops}
        if reveal_mode != "RANDOM":
            forms = TITLE_FORMS.get(lang, TITLE_FORMS["ko"])
            # 같은 지역 코스가 한 번에 여럿이면 순서대로 다음 모양 (문자열 seed는 실행마다 같다)
            start = random.Random(f"{seed}:{plan.region}").randrange(len(forms))
            row["title_form"] = forms[(start + i) % len(forms)]
        if any(_is_quiet(c) for c in picks):  # 어느 장소인지는 알리지 않는다 (RANDOM 순서·종류 숨김)
            row["quiet"] = True
        out.append(row)
    return out


# ---------- LLM 답 검사 ----------


class CardItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int
    title: str
    summary: str


class CardTextOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cards: list[CardItem]


def _too_long(text: str, lang: str, max_chars: int, max_words: int) -> bool:
    if lang == "en":
        return len(text.split()) > max_words
    return len(text) > max_chars


def check_cards(
    out: CardTextOutput, count: int, lang: str, banned: Banned, lone: frozenset[str] = frozenset()
) -> list[str]:
    """코드 검사: cards 길이·index, 금지어·하나뿐인 시설(lone), 길이, 언어. 문제 한 줄씩 (없으면 빈 목록)."""
    lim = copy_limits()
    problems: list[str] = []
    if len(out.cards) != count:
        problems.append(f"cards 길이가 {len(out.cards)}이다 ({count}이어야 한다)")
    if sorted(c.index for c in out.cards) != list(range(count)):
        problems.append(f"index가 0부터 {count - 1}까지 한 번씩이 아니다")
    for c in out.cards:
        for label, text, mc, mw in (
            ("title", c.title, lim["title_max_chars"], lim["title_max_words"]),
            ("summary", c.summary, lim["summary_max_chars"], lim["summary_max_words"]),
        ):
            where = f"index {c.index}의 {label}"
            if not text.strip():
                problems.append(f"{where}가 비어 있다")
                continue
            hits = [*find_banned(text, banned), *_lone_hits(text, lone)]
            if hits:
                problems.append(f"{where}에 쓰면 안 되는 이름이 있다: {', '.join(hits)} (지우고 다른 말로)")
            if _too_long(text, lang, mc, mw):
                limit = f"{mw}단어" if lang == "en" else f"{mc}자"
                problems.append(f"{where}가 너무 길다 ({limit} 안쪽이어야 한다)")
            if lang == "en" and _HANGUL.search(text):
                problems.append(f"{where}에 한글이 섞여 있다 (영어로만)")
    return problems


# ---------- 템플릿 ----------


def _focus_label(plan: PlanDraft, by_id: dict[str, Candidate], lang: str) -> str:
    picks = [by_id[s.place_id] for s in plan.stops if s.place_id in by_id]
    focus = _focus(picks, 1)
    if not focus:
        return "" if lang == "ko" else "A"
    if lang == "ko":
        return focus[0]
    en = {c["name_ko"]: c["name_en"] for c in load("categories.json")["categories"]}
    return en.get(focus[0], "A")


def _number_duplicates(cards: list[CardItem], lang: str) -> list[CardItem]:
    """제목이 같은 카드끼리는 뒤에 1, 2, 3...을 붙여 구분한다 (순서는 코스 순서)."""
    seen: dict[str, int] = {}
    total: dict[str, int] = {}
    for c in cards:
        total[c.title] = total.get(c.title, 0) + 1
    out: list[CardItem] = []
    for c in cards:
        if total[c.title] > 1:
            seen[c.title] = seen.get(c.title, 0) + 1
            c = c.model_copy(update={"title": f"{c.title} {seen[c.title]}"})
        out.append(c)
    return out


def template_copies(
    plans: list[PlanDraft], candidates: list[Candidate], lang: str
) -> list[CardItem]:
    by_id = {c.place_id: c for c in candidates}
    out: list[CardItem] = []
    for i, plan in enumerate(plans):
        label = _focus_label(plan, by_id, lang)
        if lang == "en":
            title, summary = TEMPLATE_EN_TITLE.format(focus=label), TEMPLATE_EN_SUMMARY
        else:
            title, summary = TEMPLATE_KO_TITLE.format(focus=label).strip(), TEMPLATE_KO_SUMMARY
        out.append(CardItem(index=i, title=title, summary=summary))
    return _number_duplicates(out, lang)


# ---------- 만들기 ----------


@dataclass
class CardCopyResult:
    cards: list[CardItem]
    source: Literal["llm", "template"]
    calls: int = 0  # LLM 호출 수 (재요청 포함)
    problems: list[str] = field(default_factory=list)  # 마지막 실패 이유 (템플릿으로 끝났을 때)
    unresolved: list[str] = field(default_factory=list)


def _season(request: GenerateRequest) -> str:
    return _SEASONS[request.trip_date.month]


def _values(
    request: GenerateRequest, plans_json: str, plan_count: int
) -> dict[str, str]:
    lim = copy_limits()
    return {
        "app_name": APP_NAME,
        "plan_count": str(plan_count),
        "lang": request.lang,
        "title_max_chars": str(lim["title_max_chars"]),
        "title_max_words": str(lim["title_max_words"]),
        "summary_max_chars": str(lim["summary_max_chars"]),
        "summary_max_words": str(lim["summary_max_words"]),
        "reveal_mode": request.reveal_mode,
        "party_male": str(request.male_count),
        "party_female": str(request.female_count),
        "party_type": party_type(request.male_count, request.female_count),
        "season": _season(request),
        "weekday": _WEEKDAYS[request.trip_date.weekday()],
        "plans_for_copy_json": plans_json,
    }


def make_card_copies(
    request: GenerateRequest,
    plans: list[PlanDraft],
    candidates: list[Candidate],
    *,
    client: LLMClient | None = None,
    deadline: float | None = None,
    seed: int = 0,
) -> CardCopyResult:
    """plans(검증 통과한 코스)마다 제목·소개를 만든다. 실패하면 템플릿. 예외는 밖으로 내지 않는다.

    deadline: time.monotonic() 기준 마감. 다음 호출이 끝날 여유가 없으면 부르지 않는다.
    """
    lang = request.lang
    try:
        return _make(request, plans, candidates, client, deadline, seed)
    except Exception as e:  # 카드 글 때문에 코스 생성이 실패하면 안 된다
        log.warning("카드 글 만들기 오류, 템플릿을 쓴다: %s", e)
        return CardCopyResult(
            cards=template_copies(plans, candidates, lang), source="template", problems=[str(e)]
        )


def _make(
    request: GenerateRequest,
    plans: list[PlanDraft],
    candidates: list[Candidate],
    client: LLMClient | None,
    deadline: float | None,
    seed: int,
) -> CardCopyResult:
    lang = request.lang
    count = len(plans)
    banned = build_banned(candidates)
    # 이 코스들에 든 곳만 막는다. 코스에 없는 시설 말까지 막으면 멀쩡한 글도 다시 쓰게 된다
    used = {s.place_id for p in plans for s in p.stops}
    here = {place_type(c) for c in candidates if c.place_id in used}
    lone = lone_types(candidates) & here if request.reveal_mode == "PARTIAL" else frozenset()
    plans_json = json.dumps(
        plans_for_copy(
            plans, candidates, banned, reveal_mode=request.reveal_mode, seed=seed, lang=lang
        ),
        ensure_ascii=False,
        separators=(",", ":"),
    )
    system_tpl, user_tpl = load_templates(COPY_PROMPT_FILE)
    values = _values(request, plans_json, count)
    system, base_user = fill(system_tpl, values), fill(user_tpl, values)
    unresolved = unresolved_names(system, base_user)

    def fallback(problems: list[str], calls: int) -> CardCopyResult:
        return CardCopyResult(
            cards=template_copies(plans, candidates, lang),
            source="template",
            calls=calls,
            problems=problems,
            unresolved=unresolved,
        )

    if unresolved:  # 채우지 못한 자리가 있으면 지어내지 않고 템플릿으로
        return fallback([f"프롬프트 자리를 채우지 못했다: {', '.join(unresolved)}"], 0)

    lim = copy_limits()
    max_calls = 1 + lim["copy_max_retries"]
    per_request = 1 + int(rules()["llm_transport_retries"])  # complete_json 한 번이 부르는 최대 횟수
    user = base_user
    problems: list[str] = []
    calls = 0
    while calls < max_calls:
        timeout: float | None = None
        if deadline is not None:
            # 남은 시간에서 여유분을 빼고, 앞으로 부를 수 있는 모든 호출(재요청·네트워크 재시도)에 나눠 준다.
            # 호출마다 이 값을 넘지 않으니 모두 합쳐도 마감 안이다. 일찍 끝나면 다음 호출이 더 받는다.
            budget = deadline - time.monotonic() - lim["copy_deadline_margin_sec"]
            timeout = budget / ((max_calls - calls) * per_request)
            if timeout < lim["copy_min_call_sec"]:
                return fallback(problems or ["시간이 부족해 카드 글을 만들지 않았다"], calls)
        out = complete_json(system, user, CardTextOutput, client=client, timeout_sec=timeout)
        calls += 1
        if isinstance(out, LLMError):
            problems = [out.message]
            if out.kind in ("config", "transport"):  # 다시 물어도 소용없다
                return fallback(problems, calls)
        else:
            problems = check_cards(out, count, lang, banned, lone)
            if not problems:
                ordered = sorted(out.cards, key=lambda c: c.index)
                return CardCopyResult(cards=ordered, source="llm", calls=calls, unresolved=unresolved)
        lines = "\n".join(f"- {p}" for p in problems)
        user = f"{base_user}\n\n[이전 답의 문제 — 고쳐서 JSON만 다시 답하라]\n{lines}"
    return fallback(problems, calls)


def apply_titles(plans: list[PlanDraft], cards: list[CardItem]) -> list[PlanDraft]:
    """카드 title을 PlanDraft.title에 넣은 새 목록 (원본은 그대로)."""
    by_index = {c.index: c for c in cards}
    return [
        p.model_copy(update={"title": by_index[i].title}) if i in by_index else p
        for i, p in enumerate(plans)
    ]

