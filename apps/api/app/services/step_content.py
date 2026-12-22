"""여행 단계의 키워드 태그·미션 (B9, tags-missions 스킬).

1. 소영 님 app.agent.tags.make_tags_missions(steps, party, lang, forbidden=...) (A6)을
   rules.json tags_timeout_sec 안에 부른다.
   - steps의 tag_material이 비면 sub_tags를 ' | '로 이어서 넣는다.
   - forbidden은 {seq: 그 장소 이름 조각}. 함수가 forbidden을 받지 않으면 넘기지 않는다.
2. 함수가 없거나, 시간이 넘거나, 실패하거나, 그 단계 결과가 비면 장소 풀 재료로 만든 템플릿을 쓴다 (로그만).

템플릿:
- 태그: places.sub_tags(노션 세부 태그)에서 장소·지역 이름이 든 것을 빼고 최대 MAX_TAGS개.
  없으면 카테고리 이름. 영어 여행은 카테고리의 영어 이름.
- 미션: place_missions에서 1개. 정답을 확인한 퀴즈(answer_verified) → 찾기·기록·구매·체험 → 사진 순.
  확인 안 된 퀴즈는 쓰지 않는다. 일행이 min_party(없으면 2)명 이상이면 게임 미션 1개를 더한다.
  쓸 미션이 없으면 기록 미션 하나 (GENERIC_RECORD).
퀴즈 정답(accepted_answers)은 서버 저장용이다. 응답에는 serialize_public_step이 계약 칸만 낸다.
"""

from __future__ import annotations

import inspect
import logging
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

from agent_io import MissionMaterial, StepMaterial, StepTagsMissions

from app import config
from app.repo.place_names import english_parts
from app.repo.places import MissionRow, Place
from app.services.cards import name_parts

log = logging.getLogger(__name__)

TagsFn = Callable[..., list]
MAX_TAGS = 3  # tags-missions 스킬 "장소마다 3개 안팎"
GAME_MIN_PARTY = 2  # spec 10장 "2명 이상이면 게임 미션" (min_party가 비었을 때)
MISSION_ORDER = {"퀴즈": 0, "찾기": 1, "기록": 2, "구매·체험": 3, "사진": 4}
GENERIC_RECORD = {"ko": "이곳에서 가장 기억에 남는 것을 한 줄로 남겨 보세요.",
                  "en": "Write one line about what you'll remember most here."}


def load_tags_fn() -> tuple[TagsFn | None, str]:
    try:
        from app.agent.tags import make_tags_missions  # type: ignore[import-not-found]

        return make_tags_missions, "agent"
    except ImportError as e:
        if getattr(e, "name", "") not in ("app.agent", "app.agent.tags"):
            log.warning("app.agent.tags를 불러오지 못해 템플릿 태그·미션을 씁니다: %s", e)
        return None, "template"


# ---------------------------------------------------------------- 재료
def _usable(m: MissionRow) -> bool:
    return m.mission_type != "퀴즈" or (m.answer_verified and bool(m.accepted_answers))


def tag_material(place: Place) -> str | None:
    """A6에 줄 태그 재료. tag_material이 비면 sub_tags(노션 세부 태그)를 ' | '로 이어서 쓴다."""
    if place.tag_material and place.tag_material.strip():
        return place.tag_material
    return " | ".join(t for t in place.sub_tags if t.strip()) or None


def forbidden_words(place: Place) -> list[str]:
    """A6 태그 검사에 넘길 그 장소의 이름 조각 (전체·괄호 앞·첫 낱말). 별칭 꼴은 A6가 다시 쪼갠다."""
    return sorted(name_parts(place.name))


def step_material(seq: int, place: Place) -> StepMaterial:
    return StepMaterial(
        seq=seq, place_id=place.id, categories=list(place.categories), tag_material=tag_material(place),
        story=place.story,
        missions=[MissionMaterial(type=m.mission_type, prompt_material=m.prompt,
                                  answer=", ".join(m.accepted_answers) if m.accepted_answers else None,
                                  answer_verified=m.answer_verified)
                  for m in place.missions if _usable(m)],
    )


def _leaks(tag: str, place: Place) -> bool:
    banned = name_parts(place.name) | set(config.enabled_regions())
    return (any(b and b in tag for b in banned)
            or any(b in tag.casefold() for b in english_parts(place.name_en)))


def template_tags(place: Place, lang: str = "ko") -> list[str]:
    if lang == "en":  # 세부 태그는 한국어뿐이라 영어 여행에는 카테고리의 영어 이름을 쓴다
        names = {c["name_ko"]: c["name_en"] for c in config.load("categories.json")["categories"]}
        return [names.get(c, c) for c in place.categories]
    tags = [t for t in place.sub_tags if t and not _leaks(t, place)][:MAX_TAGS]
    return tags or list(place.categories)


def _mission(type_: str, prompt: str, answers=None, photo_question: str | None = None) -> dict:
    m = {"mission_id": str(uuid.uuid4()), "type": type_, "prompt": prompt, "skippable": True}
    if answers:
        m["accepted_answers"] = list(answers)
    if type_ == "사진":  # 판정 질문은 서버만 본다 (B9-1). 칸이 비면 미션 글로 묻는다
        m["photo_question"] = photo_question or prompt
    return m


def template_missions(place: Place, party: int, lang: str = "ko") -> list[dict]:
    rows = [m for m in place.missions if _usable(m)]
    main = sorted((m for m in rows if m.mission_type != "게임"),
                  key=lambda m: MISSION_ORDER.get(m.mission_type, len(MISSION_ORDER)))
    out = [_mission(main[0].mission_type, main[0].prompt, main[0].accepted_answers,
                    main[0].photo_check_question)] if main else []
    game = next((m for m in rows
                 if m.mission_type == "게임" and party >= (m.min_party or GAME_MIN_PARTY)), None)
    if game is not None:
        out.append(_mission("게임", game.prompt))
    return out or [_mission("기록", GENERIC_RECORD.get(lang, GENERIC_RECORD["ko"]))]


# ---------------------------------------------------------------- A6 결과 합치기
def _from_agent(got: StepTagsMissions, place: Place) -> tuple[list[str], list[dict]]:
    tags = [t for t in got.tags if t and not _leaks(t, place)]
    verified_quiz = [m for m in place.missions if m.mission_type == "퀴즈" and _usable(m)]
    photos = [m for m in place.missions if m.mission_type == "사진"]
    missions = []
    for m in got.missions:
        d = {"mission_id": m.mission_id, "type": m.type, "prompt": m.prompt, "skippable": True}
        try:
            uuid.UUID(m.mission_id)
        except ValueError:
            d["mission_id"] = str(uuid.uuid4())  # 계약 Mission.mission_id는 uuid
        # A6 Mission에는 정답 칸이 없다: 그 장소의 확인된 퀴즈가 하나뿐일 때만 그 정답으로 채점한다
        if m.type == "퀴즈" and len(verified_quiz) == 1:
            d["accepted_answers"] = list(verified_quiz[0].accepted_answers)
        if m.type == "사진":  # 그 장소 사진 미션이 하나뿐이면 그 판정 질문, 아니면 A6가 만든 미션 글
            d["photo_question"] = (photos[0].photo_check_question if len(photos) == 1 else None) or m.prompt
        missions.append(d)
    return tags, missions


def _accepts_forbidden(fn: TagsFn) -> bool:
    """fn이 forbidden 인자를 받나 (A6 make_tags_missions는 받고, 예전 꼴의 함수는 안 받는다)."""
    try:
        params = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(p.name == "forbidden" or p.kind is inspect.Parameter.VAR_KEYWORD for p in params)


def _call_agent(fn: TagsFn, materials: list[StepMaterial], party: int, lang: str,
                timeout: float, forbidden: dict[int, list[str]] | None = None) -> dict[int, StepTagsMissions]:
    pool = ThreadPoolExecutor(max_workers=1)
    kwargs = {"forbidden": forbidden} if forbidden and _accepts_forbidden(fn) else {}
    try:
        raw = pool.submit(fn, materials, party, lang, **kwargs).result(timeout=timeout)
        out = {}
        for item in raw or []:
            got = item if isinstance(item, StepTagsMissions) else StepTagsMissions.model_validate(item)
            out[got.seq] = got
        return out
    except FutureTimeout:
        log.warning("make_tags_missions가 %s초를 넘어 템플릿을 씁니다", timeout)
    except Exception:
        log.exception("make_tags_missions 실패 — 템플릿을 씁니다")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return {}


def build_step_content(places: list[Place], party: int, lang: str = "ko", fn: TagsFn | None = None,
                       timeout: float | None = None) -> list[tuple[list[str], list[dict]]]:
    """places는 방문 순서. 단계마다 (tags, missions). 태그는 비지 않는다."""
    timeout = timeout if timeout is not None else config.rules()["tags_timeout_sec"]
    agent: dict[int, StepTagsMissions] = {}
    if fn is not None:
        materials = [step_material(i, p) for i, p in enumerate(places, 1)]
        forbidden = {i: forbidden_words(p) for i, p in enumerate(places, 1)}
        agent = _call_agent(fn, materials, party, lang, timeout, forbidden)
    out = []
    for seq, place in enumerate(places, 1):
        tags, missions = _from_agent(agent[seq], place) if seq in agent else ([], [])
        if not tags:
            tags = template_tags(place, lang)
        if not missions:
            missions = template_missions(place, party, lang)
        out.append((tags, missions))
    return out
