"""코스 고르기 프롬프트(prompts/course_planner_system.v1.md) 읽기와 {{...}} 채우기.

값은 config/*.json과 요청에서만 얻는다. 값을 알 수 없는 자리는 지어내지 않고 {{이름}} 그대로 둔다
(RenderedPrompt.unresolved에 이름이 남는다).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date

from agent_io import Candidate, GenerateRequest

from app.clock import KST
from app.config import load, rules
from app.paths import PROMPTS_DIR
from app.services.generate import CARD_COUNT

# main의 이름(이름 변경 PR #11 반영). 바꿀 때는 여기 한 곳만 고친다.
APP_NAME = "Mystery Trip"
NO_FEW_SHOT = "(예시 없음)"
NO_THEMES = "(지정 없음 — 코스마다 중심 카테고리를 다르게 한다)"
# 카드 수. 계약 GenerateResponse.cards는 3장 고정이라 rules.json에 키가 없다. 서버 값을 그대로 쓴다.
PLAN_COUNT = CARD_COUNT

# LLM에 보내는 Candidate 칸 (토큰 절약). 운영시간 원문·교통 메모는 넣지 않는다.
CANDIDATE_FIELDS = {
    "place_id",
    "name",
    "categories",
    "hidden_level",
    "indoor",
    "local_shop",
    "stay_min",
    "fee_adult",
    "open_windows",
    "always_open",
}



@dataclass(frozen=True)
class PromptSet:
    """코스 고르기 프롬프트 한 벌: 조합 프롬프트 + 다시 고르기 프롬프트 + LLM에 보내는 후보 칸."""

    version: str
    planner_file: str
    replan_file: str
    replan_version: str
    candidate_fields: frozenset[str]
    keeps_short_stay: bool = False  # 강도의 범위보다 짧은 장소는 후보의 stay_min을 그대로 쓰게 한다


# 버전 이름은 여기서만 정한다. v3부터는 후보에 좌표(lat, lng)를 같이 보낸다 (가까운 곳끼리 묶게 하려고).
# v2의 후보 칸은 그대로 둔다 (v2 결과를 다시 돌려도 같은 입력이 되게).
PROMPT_SETS: dict[str, PromptSet] = {
    "v2": PromptSet(
        "v2", "course_planner_system.v2.md", "course_replan.v1.md", "v1", frozenset(CANDIDATE_FIELDS)
    ),
    "v3": PromptSet(
        "v3",
        "course_planner_system.v3.md",
        "course_replan.v2.md",
        "v2",
        frozenset(CANDIDATE_FIELDS | {"lat", "lng"}),
    ),
    "v4": PromptSet(
        "v4",
        "course_planner_system.v4.md",
        "course_replan.v3.md",
        "v3",
        frozenset(CANDIDATE_FIELDS | {"lat", "lng"}),
        keeps_short_stay=True,
    ),
}
# 서버가 쓰는 기본 버전. 바꿀 때는 여기 한 곳만 고친다.
DEFAULT_PROMPT_VERSION = "v4"


def prompt_set(version: str | None = None) -> PromptSet:
    key = version or DEFAULT_PROMPT_VERSION
    if key not in PROMPT_SETS:
        raise ValueError(f"알 수 없는 프롬프트 버전: {key} (있는 것: {', '.join(PROMPT_SETS)})")
    return PROMPT_SETS[key]


PROMPT_VERSION = DEFAULT_PROMPT_VERSION
PROMPT_FILE = prompt_set().planner_file

_PLACEHOLDER = re.compile(r"\{\{(\w+)\}\}")
_SECTION = re.compile(r"^## (SYSTEM|USER)\b.*$", re.MULTILINE)
_ANY_H2 = re.compile(r"^## ", re.MULTILINE)
_WEEKDAYS = "월화수목금토일"


@dataclass(frozen=True)
class RenderedPrompt:
    system: str
    user: str
    place_count: int
    unresolved: list[str] = field(default_factory=list)


def load_templates(filename: str | None = None) -> tuple[str, str]:
    """(SYSTEM 본문, USER 본문). 두 절 밖의 글(머리말·메모)은 버린다."""
    text = (PROMPTS_DIR / (filename or PROMPT_FILE)).read_text(encoding="utf-8")
    found: dict[str, str] = {}
    for m in _SECTION.finditer(text):
        nxt = _ANY_H2.search(text, m.end())
        found[m.group(1)] = text[m.end() : nxt.start() if nxt else len(text)].strip()
    user = found["USER"]
    # USER 절은 ``` 한 덩어리로 적혀 있다. 울타리 줄은 보내지 않는다.
    lines = user.splitlines()
    if lines and lines[0].startswith("```") and lines[-1].startswith("```"):
        user = "\n".join(lines[1:-1]).strip()
    return found["SYSTEM"], user


def fill(template: str, values: dict[str, str]) -> str:
    return _PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group(0)), template)


def unresolved_names(*texts: str) -> list[str]:
    names: set[str] = set()
    for t in texts:
        names.update(_PLACEHOLDER.findall(t))
    return sorted(names)


def party_type(male: int, female: int) -> str:
    """일행 유형: 혼자 / 데이트(남1·여1) / 친구(같은 성별) / 혼성 그룹(3명 이상 섞임)."""
    total = male + female
    if total == 1:
        return "혼자"
    if male and female:
        return "데이트" if total == 2 else "혼성 그룹"
    return "친구"


def candidates_json(
    candidates: list[Candidate], fields: frozenset[str] | set[str] = CANDIDATE_FIELDS
) -> str:
    rows = [c.model_dump(mode="json", include=set(fields)) for c in candidates]
    # open_windows 시각은 +09:00이 붙은 채로 나간다. 모델이 KST로 읽는다.
    return json.dumps(rows, ensure_ascii=False, separators=(",", ":"))


HOME = "대전"  # 프롬프트 파일에 적힌 출발 지역


def _intensity_row(code: str) -> dict:
    for row in load("intensity.json")["intensities"]:
        if row["code"] == code:
            return row
    raise ValueError(f"알 수 없는 일정 강도: {code}")


def intensity_info(code: str) -> tuple[str, int]:
    row = _intensity_row(code)
    return row["name_ko"], row["place_count"]


def sunset_time(trip_date: date) -> str:
    """요청 날짜의 달로 고른 일몰 시각. 그 달 값이 없으면 sunset_default."""
    r = rules()
    return r["sunset_by_month"].get(str(trip_date.month), r["sunset_default"])


def build_values(
    request: GenerateRequest,
    candidates: list[Candidate],
    region: str,
    extra: dict[str, str] | None = None,
) -> dict[str, str]:
    row = _intensity_row(request.intensity)
    intensity_name, place_count = row["name_ko"], row["place_count"]
    r = rules()
    values = {
        "app_name": APP_NAME,
        "region": region,
        "intensity": intensity_name,
        "place_count": str(place_count),
        "plan_count": str(PLAN_COUNT),
        "stay_min_low": str(row["stay_min_low"]),
        "stay_min_high": str(row["stay_min_high"]),
        "meal_count_min": str(r["meal_count_min"]),
        "lunch_start": r["lunch_start"],
        "lunch_end": r["lunch_end"],
        "sunset_time": sunset_time(request.trip_date),
        "max_overlap_ratio": str(r["max_overlap_ratio"]),
        "party_male": str(request.male_count),
        "party_female": str(request.female_count),
        "party_type": party_type(request.male_count, request.female_count),
        "date": request.trip_date.isoformat(),
        "weekday": _WEEKDAYS[request.trip_date.weekday()],
        "depart_time": request.depart_after.astimezone(KST).strftime("%H:%M"),
        # 막차와 비교해 이른 쪽을 쓰는 계산은 서버·validator 몫. 여기서는 요청의 귀가 시각만 보낸다.
        "return_deadline": request.return_by.astimezone(KST).strftime("%H:%M"),
        "budget_per_person": str(request.budget_per_person),
        "seed": "없음" if request.seed is None else str(request.seed),
        "candidates_json": candidates_json(candidates),
        "few_shot_examples": NO_FEW_SHOT,
        "plan_themes": NO_THEMES,
    }
    values.update(extra or {})
    return values


def render_prompts(
    request: GenerateRequest,
    candidates: list[Candidate],
    region: str,
    extra: dict[str, str] | None = None,
    prompt_version: str | None = None,
) -> RenderedPrompt:
    ps = prompt_set(prompt_version)
    system_tpl, user_tpl = load_templates(ps.planner_file)
    values = build_values(request, candidates, region, extra)
    values["candidates_json"] = candidates_json(candidates, ps.candidate_fields)
    if extra and "candidates_json" in extra:
        values["candidates_json"] = extra["candidates_json"]
    system = fill(system_tpl, values)
    user = fill(user_tpl, values)
    if request.start_region != HOME:  # 대전 밖 출발 (12/22). 대전 출발이면 프롬프트 글자가 그대로다
        system = system.replace(f"{HOME}에서 출발해", f"{request.start_region}에서 출발해")
        user = user.replace(f"출발: {HOME} ", f"출발: {request.start_region} ")
    return RenderedPrompt(
        system=system,
        user=user,
        place_count=int(values["place_count"]),
        unresolved=unresolved_names(system, user),
    )
