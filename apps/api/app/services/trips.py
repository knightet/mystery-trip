"""여행 진행 (B9): 만들기 → 조회 → 도착 → 미션·건너뛰기 → 앞당기기 → 요약.

숨김 규칙 (reveal-rules 스킬, 12/20 안건 3 기본안 ②):
- LOCKED: seq·status만 (이름·좌표·하차 정류장·태그·미션 키 없음)
- OPEN: 태그·도착 예정 시각·좌표·탈 버스 번호만 (이름·하차 정류장·미션 키 없음)
- ARRIVED / DONE / SKIPPED: 이름·하차 정류장·카카오 링크·사진·미션까지
단계 숨김은 serialize_public_step 한 곳에서만 한다. 요약은 끝났거나 leave_last_place_by가 지난 뒤에만.
사용자 위치는 반경 안인지만 보고 버린다 (저장·로그 안 함).
사진은 판정에만 쓰고 버린다 (B9-1, app/services/photo.py).
열린 단계 길 안내(B9-2): 출발점은 마지막으로 도착한 장소(없으면 그 지역 도착 터미널) 좌표.
건너뛴 단계는 출발점이 아니다. 사용자 위치는 받지 않는다. 경로는 카카오 길찾기 (app/transit/route.py).
경로의 이름 숨김은 serialize_route 한 곳에서만 한다 (마지막 하차 정류장 키 없음, 장소 이름 글자는 ○).
"""

from __future__ import annotations

import hashlib
import logging
import math
import os
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime

from agent_io import ChatStep, ChatView, PlanDraft, ValidationResult

from app import config
from app.clock import KST, now_kst
from app.errors import ApiError
from app.repo.place_names import shown_name
from app.repo.places import Place, PlaceRepo
from app.repo.trips import ShareCodeTaken, StepRecord, TripRecord, TripRepo
from app.services.ahead import ContentAhead
from app.services.answers import is_correct
from app.services.bus_numbers import bus_numbers
from app.services.cards import outbound_bus, planned_leave_at, return_bus, ride_list
from app.services.photo import JudgeFn, Photo, judge
from app.services.step_content import TagsFn, build_step_content
from app.transit.route import RouteResult, RouteService
from app.validator.engine import TravelFn
from app.validator.rides import Rides, plan_rides

log = logging.getLogger(__name__)

CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # 헷갈리는 0·O·1·I·L 뺌
CODE_LEN = 8  # 계약 share_code 8자리
CODE_TRIES = 5
EARTH_RADIUS_M = 6_371_000
REVEALED = ("ARRIVED", "DONE", "SKIPPED")


@dataclass
class TripDeps:
    trips: TripRepo
    places: PlaceRepo
    tags_fn: TagsFn | None = None
    photo_judge: JudgeFn | None = None  # A6-1 판정 함수 (없으면 사진 제출은 건너뛰기 안내)
    route: RouteService | None = None  # B9-2 길 안내 (없으면 NO_KEY)
    terminal_points: dict[str, tuple[float, float]] = field(default_factory=dict)  # 'terminal:이름' → 좌표
    ahead: ContentAhead | None = None  # 코스를 고르는 동안 미리 만든 태그·미션 (없으면 그때 만든다)
    chat_fn: Callable[[ChatView], object] | None = None  # 말 알아듣기 (A10). 없으면 CHAT_UNAVAILABLE
    travel: TravelFn | None = None  # 남은 일정의 이동 시간. 없으면 거리 추정 (테스트에서 바꿔 끼운다)


def _iso(dt: datetime | None) -> str | None:
    return dt.astimezone(KST).isoformat() if dt is not None else None


# ---------------------------------------------------------------- 직렬화 (숨김은 여기서만)
def serialize_public_step(s: StepRecord, reveal_mode: str, lang: str = "ko") -> dict:
    """여행 단계 숨김은 여기 한 곳. 도착 전 단계는 _step_fields가 이름·하차 정류장·미션을 뺀다.

    B9-3: FULL 여행은 이름이 이미 공개라 (spec 공개 방식 표) 잠긴·열린 단계에도 name만 넣는다.
    하차 정류장·미션은 FULL이어도 도착 전에는 없다. PARTIAL·RANDOM은 name 키 자체가 없다.
    영어 여행(lang=en)의 이름은 '영어 · 한국어'다 (shown_name).
    """
    out = _step_fields(s, lang)
    if reveal_mode == "FULL" and s.status in ("LOCKED", "OPEN"):
        out = {"seq": out.pop("seq"), "status": out.pop("status"),
               "name": shown_name(s.name, s.name_en, lang), **out}
    return out


def _step_fields(s: StepRecord, lang: str) -> dict:
    """serialize_public_step 안에서만 부른다 (모드와 상관없는 단계별 칸)."""
    if s.status == "LOCKED":
        return {"seq": s.seq, "status": "LOCKED"}
    out = {"seq": s.seq, "status": s.status, "tags": list(s.tags),
           "planned_arrive_at": _iso(s.planned_arrive_at)}
    if s.status == "OPEN":
        out.update(lat=s.lat, lng=s.lng)  # 안건 3 기본안 ②: 열린 단계는 좌표
        # B9-2 ②': 탈 버스 번호만 (하차 정류장 이름·거리·주소는 도착 전 숨김)
        out["bus_numbers"] = bus_numbers(s.alight_stop, s.name)
        return out
    out.update(
        name=shown_name(s.name, s.name_en, lang), lat=s.lat, lng=s.lng, alight_stop=s.alight_stop,
        kakao_place_url=s.kakao_place_url, photo_url=s.photo_url,
        missions=[{k: m[k] for k in ("mission_id", "type", "prompt", "skippable")} for m in s.missions],
        mission_result=s.mission_result, arrived_at=_iso(s.arrived_at),
    )
    return out


def serialize_chat_step(s: StepRecord, reveal_mode: str, lang: str) -> ChatStep:
    """대화 AI에 보여 줄 안 간 단계 (12/23). 여행자가 지금 볼 수 있는 것만:
    이름은 FULL, 카테고리는 FULL·PARTIAL, 태그는 열린 단계만. 좌표·정류장·place_id는 넣을 칸이 없다."""
    return ChatStep(seq=s.seq, status=s.status,
                    name=shown_name(s.name, s.name_en, lang) if reveal_mode == "FULL" else None,
                    category=s.category if reveal_mode in ("FULL", "PARTIAL") else None,
                    tags=list(s.tags) if s.status == "OPEN" else [])


def serialize_change(change: dict, place: Place | None, reveal_mode: str, lang: str) -> dict:
    """일정 바꾸기 제안 (계약 TripChangeProposal). place는 새로 넣을 장소(SWAP), 뺄 때는 None.
    숨김은 serialize_public_step과 같다: 이름은 FULL, 카테고리는 FULL·PARTIAL에만 키가 있다."""
    out = dict(change)
    if place is not None and reveal_mode == "FULL":
        out["name"] = shown_name(place.name, place.name_en, lang)
    if place is not None and reveal_mode in ("FULL", "PARTIAL"):
        out["category"] = place.categories[0]
    return out


# 경로 글자에서 가릴 장소 이름 (B9-2). 흔한 뒷말을 뗀 앞부분도 가린다: '이응노미술관' → '이응노'
_SUFFIXES = ("사적공원", "미술관", "박물관", "기념관", "전시관", "과학관", "도서관", "천문대", "전망대",
             "공원", "시장", "성당", "마을", "거리", "광장", "본점")
_GENERIC = {"본점", "입구", "정류장", "정류소", "공원", "시장", "광장", "마을", "거리", "앞", "건너편"}
_STOP_WORD = re.compile(r"([가-힣A-Za-z0-9·]{2,}?)\s*(?:정류장|정류소|역)")


def _hide_words(s: StepRecord) -> list[str]:
    regions = {r["name_ko"] for r in config.load("regions.json")["regions"]}
    words = {s.name, *re.split(r"[\s()（）\[\]·,/]+", s.name or "")}
    words |= set(_STOP_WORD.findall(s.alight_stop or ""))  # 하차 정류장 이름 (도착 전 숨김 대상)
    for w in list(words):
        for suf in _SUFFIXES:
            if w.endswith(suf) and len(w) - len(suf) >= 2:
                words.add(w[: -len(suf)])
    keep = {w for w in words if w and len(w) >= 2 and w not in _GENERIC and w not in regions}
    return sorted(keep, key=len, reverse=True)


def _hide(text: str | None, words: list[str]) -> str | None:
    if text is None:
        return None
    for w in words:
        text = text.replace(w, "○" * len(w))
    return text


def serialize_route(s: StepRecord, r: RouteResult, reveal_mode: str | None = None) -> dict:
    """열린 단계 길 안내. 내리는 정류장 키는 없고, 정류장·노선 글자의 장소 이름은 ○로 가린다.
    FULL 여행은 장소 이름이 이미 보이므로(B9-3) 가리지 않는다 (12/22). 공개 방식을 모르면 가린다."""
    out = {"seq": s.seq, "available": r.available, "provider": r.provider, "attribution": r.attribution,
           "total_minutes": r.total_minutes, "fare": r.fare, "legs": []}
    if not r.available:
        out["reason"] = r.reason
        return out
    words = [] if reveal_mode == "FULL" else _hide_words(s)
    for leg in r.legs:
        d = {"mode": leg.mode, "minutes": leg.minutes, "distance_m": leg.distance_m,
             "path": [[round(lat, 6), round(lng, 6)] for lat, lng in leg.path]}
        if leg.mode != "WALK":
            d.update(line=_hide(leg.line or "", words), board_stop=_hide(leg.board_stop or "", words),
                     stops=leg.stops or 0, headway_min=leg.headway_min)
        out["legs"].append(d)
    return out


def _times(t: TripRecord) -> dict:
    return {"leave_last_place_by": _iso(t.leave_last_place_by), "return_alert_at": _iso(t.return_alert_at)}


def can_chat(t: TripRecord) -> bool:
    """지금 대화로 일정을 바꿀 수 있나 (12/23): 켜져 있고, 여행 중이고, 한 곳은 가 봤고, 안 간 곳이 남았다."""
    return (os.getenv("TRIP_CHAT", "").strip().lower() == "on" and t.status == "IN_PROGRESS"
            and any(s.arrived_at is not None for s in t.steps)
            and any(s.status in ("OPEN", "LOCKED") for s in t.steps))


@dataclass
class TripGuide:
    """여행 첫 차·돌아가는 차 (계약 TripPublic.outbound_bus·return_bus). 화면 안내용."""

    outbound_bus: dict | None = None
    return_bus: dict | None = None
    outbound_rides: list[dict] = field(default_factory=list)
    return_rides: list[dict] = field(default_factory=list)
    planned_leave_at: datetime | None = None


def serialize_trip(t: TripRecord, guide: TripGuide | None = None) -> dict:
    """guide: trip_guide로 구한다. 없으면 두 칸 모두 null."""
    g = guide or TripGuide()
    return {"share_code": t.share_code, "trip_date": t.trip_date.isoformat(), "reveal_mode": t.reveal_mode,
            "region": t.region, "status": t.status, "current_seq": t.current_seq, "stamps": t.stamps,
            "steps": [serialize_public_step(s, t.reveal_mode, t.lang) for s in t.steps], **_times(t),
            "outbound_bus": g.outbound_bus, "return_bus": g.return_bus,
            "outbound_rides": g.outbound_rides, "return_rides": g.return_rides,
            "planned_leave_at": _iso(g.planned_leave_at),
            "start_region": t.start_region, "end_region": t.end_region, "can_chat": can_chat(t)}


def _rides(deps: TripDeps, trip: TripRecord) -> Rides:
    return plan_rides(deps.places.transit_routes, trip.start_region, trip.region, trip.end_region,
                      deps.places.direct_routes)


def trip_guide(deps: TripDeps, trip: TripRecord, check: ValidationResult | None = None) -> TripGuide:
    """고른 카드의 검증 결과(카드와 같은 첫 차·귀가 차)와 지역 가는 편·오는 편 교통편.

    check가 없으면 여행을 만든 코스 기록(generation)에서 읽는다.
    대화로 일정을 바꿨으면 돌아가는 차는 바꾼 뒤의 검증 결과(current_check)로 만든다.
    거기에 타고 온 차는 없다.
    대전 시내는 지역 교통편이 없어 코스 기록을 더 읽지 않는다.
    화면 안내용 칸이라 읽다 실패해도 여행 응답은 막지 않고 빈 안내로 둔다.
    """
    try:
        rides = _rides(deps, trip)
        if not rides.going and not rides.returning:
            return TripGuide()
        if check is None:
            checks = (deps.trips.generation(trip.generation_id) or {}).get("checks") or []
            if trip.plan_index >= len(checks):
                return TripGuide()
            check = ValidationResult.model_validate(checks[trip.plan_index])
        party = trip.male_count + trip.female_count
        home = ValidationResult.model_validate(trip.current_check["check"]) if trip.current_check else check
        return TripGuide(outbound_bus=outbound_bus(check, rides.going[0]) if rides.going else None,
                         return_bus=return_bus(home, rides.inbound),
                         outbound_rides=ride_list(check, rides.going, party),
                         return_rides=ride_list(home, rides.returning, party),
                         planned_leave_at=planned_leave_at(home, rides.inbound))
    except Exception:  # noqa: BLE001 — 안내 칸 때문에 여행 조회가 깨지면 안 된다
        log.warning("첫 차·돌아가는 차를 찾지 못함 %s", trip_ref(trip.share_code), exc_info=True)
        return TripGuide()



def rides_home(deps: TripDeps, trip: TripRecord, check: ValidationResult) -> list[dict]:
    """이 검증 결과대로 다니면 타고 돌아오는 차들 (return_rides와 같은 모양)."""
    return ride_list(check, _rides(deps, trip).returning, trip.male_count + trip.female_count)


def serialize_summary(t: TripRecord) -> dict:
    steps = [{"seq": s.seq, "status": s.status, "name": shown_name(s.name, s.name_en, t.lang),
              "category": s.category, "tags": list(s.tags),
              "lat": s.lat, "lng": s.lng, "alight_stop": s.alight_stop, "kakao_place_url": s.kakao_place_url,
              "mission_result": s.mission_result, "arrived_at": _iso(s.arrived_at)} for s in t.steps]
    return {"share_code": t.share_code, "trip_date": t.trip_date.isoformat(), "reveal_mode": t.reveal_mode,
            "region": t.region, "status": t.status, "stamps": t.stamps, "steps": steps, **_times(t)}


# ---------------------------------------------------------------- 공통
def trip_ref(code: str) -> str:
    """로그용 여행 표시. 공유 코드 원문은 로그에 남기지 않는다 (B10)."""
    return "trip#" + hashlib.sha256(code.strip().upper().encode()).hexdigest()[:8]


def _load(deps: TripDeps, code: str) -> TripRecord:
    trip = deps.trips.load(code.strip().upper())
    if trip is None:
        raise ApiError("TRIP_NOT_FOUND", trip_ref(code))
    return trip


def _step(trip: TripRecord, seq: int) -> StepRecord:
    step = trip.step(seq)
    if step is None:
        raise ApiError("STEP_NOT_FOUND", f"{trip_ref(trip.share_code)} seq={seq}")
    return step


def _open_next(trip: TripRecord, step: StepRecord, now: datetime) -> StepRecord | None:
    """step을 끝낸 뒤 다음 단계를 연다. 마지막이면 여행을 끝낸다."""
    nxt = trip.step(step.seq + 1)
    if nxt is None:
        trip.status, trip.finished_at = "FINISHED", now
        return None
    if nxt.status == "LOCKED":
        nxt.status, nxt.opened_at = "OPEN", now
    trip.current_seq = nxt.seq
    return nxt


def _new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LEN))


# ---------------------------------------------------------------- 만들기
def create_trip(deps: TripDeps, generation_id: str, plan_index: int, reveal_mode: str) -> dict:
    gen = deps.trips.generation(generation_id)
    if gen is None or gen.get("error_code") or not gen.get("plans"):
        raise ApiError("GENERATION_NOT_FOUND", str(generation_id))
    request = gen["request"]
    if request.get("reveal_mode") != reveal_mode:
        raise ApiError("REVEAL_MODE_MISMATCH", f"{request.get('reveal_mode')} != {reveal_mode}")
    plans, checks = gen["plans"], gen.get("checks") or []
    if plan_index >= len(plans) or plan_index >= len(checks):
        raise ApiError("VALIDATION_ERROR", f"plan_index {plan_index} / {len(plans)}")
    plan = PlanDraft.model_validate(plans[plan_index])
    check = ValidationResult.model_validate(checks[plan_index])

    pool = {p.id: p for p in deps.places.places(plan.region, verified_only=False)}  # DB 한 번에 읽기
    missing = [s.place_id for s in plan.stops if s.place_id not in pool]
    if missing:
        raise ApiError("INTERNAL_ERROR", f"장소 없음 {missing}")
    places = [pool[s.place_id] for s in plan.stops]
    stays = {t.place_id: t for t in check.timeline if t.kind == "STAY" and t.place_id}
    party = int(request["male_count"]) + int(request["female_count"])
    lang = request.get("lang") or "ko"
    content = None
    if deps.ahead is not None:
        content = deps.ahead.take(generation_id, plan_index, config.rules()["tags_timeout_sec"])
    if content is None or len(content) != len(places):
        content = build_step_content(places, party, lang, deps.tags_fn)

    now = now_kst()
    steps = []
    for seq, (place, (tags, missions)) in enumerate(zip(places, content, strict=True), 1):
        stay = stays.get(place.id)
        steps.append(StepRecord(
            seq=seq, place_id=place.id, status="OPEN" if seq == 1 else "LOCKED",
            planned_arrive_at=stay.start_at if stay else None, planned_leave_at=stay.end_at if stay else None,
            tags=tags, missions=missions, name=place.name, category=place.categories[0], lat=place.lat,
            lng=place.lng, alight_stop=place.nearest_stop, kakao_place_url=place.kakao_place_url,
            opened_at=now if seq == 1 else None, name_en=place.name_en, photo_url=place.photo_url))
    trip = TripRecord(
        share_code="", generation_id=str(generation_id), plan_index=plan_index, reveal_mode=reveal_mode,
        trip_date=date.fromisoformat(str(request["trip_date"])), male_count=int(request["male_count"]),
        female_count=int(request["female_count"]), region=plan.region,  # 모자마다 지역이 다를 수 있다
        status="IN_PROGRESS", current_seq=1, leave_last_place_by=check.leave_last_place_by,
        return_alert_at=check.return_alert_at, steps=steps, lang=lang,
        start_region=request.get("start_region") or "대전", end_region=request.get("end_region") or "대전")
    for _ in range(CODE_TRIES):
        trip.share_code = _new_code()
        try:
            deps.trips.insert(trip)
            break
        except ShareCodeTaken:
            continue
    else:
        raise ApiError("INTERNAL_ERROR", "share_code를 만들지 못함")
    return {"share_code": trip.share_code, "trip": serialize_trip(trip, trip_guide(deps, trip, check))}


def get_trip(deps: TripDeps, code: str) -> dict:
    trip = _load(deps, code)
    return serialize_trip(trip, trip_guide(deps, trip))


# ---------------------------------------------------------------- 도착
def distance_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def arrive(deps: TripDeps, code: str, seq: int, method: str = "BUTTON", lat: float | None = None,
           lng: float | None = None) -> dict:
    trip = _load(deps, code)
    step = _step(trip, seq)
    if step.status in REVEALED:  # 다시 보내도 같은 결과 (앱 재시도)
        return {"step": serialize_public_step(step, trip.reveal_mode, trip.lang), **_times(trip),
                "can_chat": can_chat(trip)}
    if step.status != "OPEN":
        raise ApiError("STEP_LOCKED", f"{trip_ref(trip.share_code)} seq={seq} {step.status}")
    if method == "GEO":
        if lat is None or lng is None:
            raise ApiError("VALIDATION_ERROR", "GEO에는 lat·lng가 필요")
        radius = config.rules()["arrival_radius_m"]
        # 위치는 여기서 비교만 하고 버린다 (저장·로그 안 함)
        if step.lat is None or step.lng is None or distance_m(lat, lng, step.lat, step.lng) > radius:
            raise ApiError("TOO_FAR", f"{trip_ref(trip.share_code)} seq={seq}", m=radius)
    step.status, step.arrived_at, step.arrive_method = "ARRIVED", now_kst(), method
    deps.trips.update(trip)
    return {"step": serialize_public_step(step, trip.reveal_mode, trip.lang), **_times(trip),
            "can_chat": can_chat(trip)}


# ---------------------------------------------------------------- 미션
def submit_mission(deps: TripDeps, code: str, seq: int, mission_id: str, action: str,
                   answer: str | None = None, photo: Photo | None = None) -> dict:
    """photo는 메모리에서 판정에만 쓰고 저장·로그하지 않는다 (B9-1). 판정 결과(통과/실패)만 남는다."""
    trip = _load(deps, code)
    step = _step(trip, seq)
    if step.status in ("DONE", "SKIPPED"):
        raise ApiError("STEP_ALREADY_DONE", f"{trip_ref(trip.share_code)} seq={seq}")
    if step.status != "ARRIVED":
        raise ApiError("STEP_LOCKED", f"{trip_ref(trip.share_code)} seq={seq} {step.status}")
    mission = next((m for m in step.missions if m["mission_id"] == str(mission_id)), None)
    if mission is None:
        raise ApiError("MISSION_NOT_FOUND", f"{trip_ref(trip.share_code)} seq={seq} {mission_id}")

    explanation = None
    if action == "SKIP":
        result = "SKIPPED"
    elif mission["type"] == "사진":
        if photo is None:
            raise ApiError("PHOTO_REQUIRED", f"{trip_ref(trip.share_code)} seq={seq}")
        question = mission.get("photo_question") or mission["prompt"]
        result = "PASSED" if judge(deps.photo_judge, photo, question) else "FAILED"
    elif photo is not None:
        raise ApiError("VALIDATION_ERROR", f"사진 미션이 아닌데 사진이 옴 ({mission['type']})")
    elif mission.get("accepted_answers"):
        if action != "ANSWER" or not (answer or "").strip():
            raise ApiError("VALIDATION_ERROR", "퀴즈는 action=ANSWER와 answer가 필요")
        result = "PASSED" if is_correct(answer, mission["accepted_answers"], mission["prompt"]) else "FAILED"
        if result == "FAILED" or answer.strip() != mission["accepted_answers"][0]:
            # 조금 다르게 적어 맞았을 때도 정확한 답을 보여 준다
            explanation = f"정답: {mission['accepted_answers'][0]}"
    else:  # 찾기·기록·구매·체험·게임, 정답 없는 퀴즈: 완료 표시
        result = "PASSED"

    # 사진이 처음 틀리면 단계를 닫지 않는다. 한 번 더 보내거나 다른 미션을 하거나 건너뛸 수 있다.
    # 앱을 껐다 켜도 이어지게, 이미 틀렸다는 표시는 저장되는 mission_result로 안다.
    try_again = result == "FAILED" and mission["type"] == "사진" and step.mission_result != "FAILED"
    now = now_kst()
    step.mission_result, step.stamp = result, result == "PASSED"
    nxt = None
    if not try_again:
        step.status, step.completed_at = "SKIPPED" if result == "SKIPPED" else "DONE", now
        nxt = _open_next(trip, step, now)
    deps.trips.update(trip)
    return {"result": result, "stamp": step.stamp, "explanation": explanation,
            "step": serialize_public_step(step, trip.reveal_mode, trip.lang),
            "next_step": serialize_public_step(nxt, trip.reveal_mode, trip.lang) if nxt is not None else None,
            **_times(trip), "can_chat": can_chat(trip)}


# ---------------------------------------------------------------- 앞당기기 · 요약
def advance(deps: TripDeps, code: str) -> dict:
    """지금 단계를 끝내고(SKIPPED, 도착 안 했으면 arrived_at=null) 다음 단계를 연다.
    여행 날짜 당일이고 예정보다 이르면 남은 단계 예정 시각을 그만큼 앞당긴다 (늦어도 뒤로 미루지는 않음)."""
    trip = _load(deps, code)
    if trip.status == "FINISHED":
        raise ApiError("TRIP_FINISHED", trip_ref(trip.share_code))
    step = _step(trip, trip.current_seq)
    now = now_kst()
    if step.status in ("OPEN", "ARRIVED"):
        step.status, step.mission_result, step.completed_at = "SKIPPED", "SKIPPED", now
    if now.date() == trip.trip_date and step.planned_leave_at is not None:
        early = step.planned_leave_at - now
        if early.total_seconds() > 0:
            for s in trip.steps:
                if s.seq > step.seq:
                    s.planned_arrive_at = s.planned_arrive_at and s.planned_arrive_at - early
                    s.planned_leave_at = s.planned_leave_at and s.planned_leave_at - early
    _open_next(trip, step, now)
    deps.trips.update(trip)
    return serialize_trip(trip, trip_guide(deps, trip))


def _origin(deps: TripDeps, trip: TripRecord, step: StepRecord) -> tuple[float, float] | None:
    """이 단계 앞에서 마지막으로 도착한(arrived_at 있음) 장소 좌표.
    도착하지 않고 건너뛴 곳은 출발점이 아니다 (미션만 건너뛴 단계는 도착했으니 출발점이다).
    앞에 도착한 장소가 없으면(1번 단계, 앞을 모두 건너뜀) 그 지역 '가는 편' 도착 터미널 좌표
    (대전 시내 코스는 없음)."""
    for prev in sorted((s for s in trip.steps if s.seq < step.seq), key=lambda s: s.seq, reverse=True):
        if prev.arrived_at is not None and prev.lat is not None and prev.lng is not None:
            return prev.lat, prev.lng
    from app.validator.engine import terminal_key

    out = _rides(deps, trip).outbound
    return deps.terminal_points.get(terminal_key(out.to_terminal)) if out else None


def step_route(deps: TripDeps, code: str, seq: int, here: tuple[float, float] | None = None) -> dict:
    """GET·POST .../route (B9-2). OPEN 단계만. 키·좌표가 없거나 카카오가 안 되면 오류 대신 available=false.

    here(휴대폰 현재 위치, POST)가 있으면 거기서 출발한다. 저장하지 않고 로그에도 남기지 않는다.
    """
    from app.transit.route import straight_m

    trip = _load(deps, code)
    step = _step(trip, seq)
    if step.status == "LOCKED":
        raise ApiError("STEP_LOCKED", f"{trip_ref(trip.share_code)} seq={seq}")
    if step.status != "OPEN":
        raise ApiError("STEP_NOT_OPEN", f"{trip_ref(trip.share_code)} seq={seq} {step.status}")
    origin = here or _origin(deps, trip, step)
    max_here_m = config.rules()["here_route_max_km"] * 1000
    if step.lat is None or step.lng is None:
        result = RouteResult.none("NO_COORDS")
    elif origin is None:
        result = RouteResult.none("NO_ORIGIN")
    elif here and straight_m(here, (float(step.lat), float(step.lng))) > max_here_m:
        result = RouteResult.none("TOO_FAR")
    elif deps.route is None:
        result = RouteResult.none("NO_KEY")
    else:
        result = deps.route.find(origin, (step.lat, step.lng))
    return serialize_route(step, result, trip.reveal_mode)


def _first_bus_depart(deps: TripDeps, trip: TripRecord, from_terminal: str) -> datetime | None:
    """코스를 만들 때 검증한 타임라인에서 첫 차(대전 쪽 터미널·역에서 떠나는 이동)의 출발 시각."""
    from app.validator.engine import terminal_key

    gen = deps.trips.generation(trip.generation_id) or {}
    checks = gen.get("checks") or []
    if trip.plan_index >= len(checks):
        return None
    timeline = ValidationResult.model_validate(checks[trip.plan_index]).timeline
    key = terminal_key(from_terminal)
    return next((t.start_at for t in timeline if t.kind == "MOVE" and t.from_id == key), None)


def departure_route(deps: TripDeps, code: str, query: str | None = None,
                    origin: tuple[float, float] | None = None) -> dict:
    """POST .../departure-route (12/22). 출발 지역 안 출발지 → 첫 차 타는 곳.
    출발 지역 안에서만 도는 코스는 1번 장소까지.

    출발지(검색어·좌표)와 카카오 검색 결과는 저장하지 않고 로그에도 남기지 않는다. 응답을 만든 뒤 버린다.
    """
    from datetime import timedelta

    from app.transit.route import straight_m
    from app.validator.engine import terminal_key

    trip = _load(deps, code)
    first = _step(trip, 1)
    rules = config.rules()
    out = next(iter(_rides(deps, trip).going), None)
    if out is not None:  # 첫 차 타는 곳
        to_terminal = out.from_terminal
        dest = deps.terminal_points.get(terminal_key(out.from_terminal))
        depart = _first_bus_depart(deps, trip, out.from_terminal)
        arrive_by = depart - timedelta(minutes=rules["departure_buffer_min"]) if depart else None
    else:  # 출발 지역 안 코스: 1번 장소 (이름은 주지 않는다)
        if first.status != "OPEN":
            raise ApiError("STEP_NOT_OPEN", f"{trip_ref(trip.share_code)} seq=1 {first.status}")
        to_terminal = None
        has = first.lat is not None and first.lng is not None
        dest = (float(first.lat), float(first.lng)) if has else None
        arrive_by = first.planned_arrive_at

    origin_name = None
    if query is not None:
        hit, why = (deps.route.find_place(query, trip.start_region) if deps.route is not None
                    else (None, "NO_KEY"))
        origin, origin_name = (hit.point, hit.name) if hit else (None, None)
    else:
        why = None

    if why is not None:
        result = RouteResult.none(why)
    elif dest is None:
        result = RouteResult.none("NO_COORDS")
    elif straight_m(origin, dest) > rules["departure_max_km"] * 1000:
        result = RouteResult.none("TOO_FAR")
    elif deps.route is None:
        result = RouteResult.none("NO_KEY")
    else:
        result = deps.route.find(origin, dest)

    # 정류장·노선 글자의 1번 장소 이름은 ○로 가린다 (FULL 여행은 이미 보이므로 그대로, #96)
    out_body = serialize_route(first, result, trip.reveal_mode)
    del out_body["seq"]
    leave_by = (arrive_by - timedelta(minutes=result.total_minutes)
                if result.available and arrive_by is not None and result.total_minutes is not None else None)
    out_body.update(origin_name=origin_name, to_terminal=to_terminal,
                    arrive_by=arrive_by.astimezone(KST).isoformat() if arrive_by else None,
                    leave_by=leave_by.astimezone(KST).isoformat() if leave_by else None)
    return out_body


def return_route(deps: TripDeps, code: str, query: str | None = None,
                 dest: tuple[float, float] | None = None) -> dict:
    """POST .../return-route (12/22). 돌아오는 차에서 내린 곳 → 고른 도착 위치.

    타고 오는 차가 없는 코스(도착 지역 안에서만 돈 코스)는 마지막으로 도착한 장소에서 떠난다.
    도착 위치(검색어·좌표)와 카카오 결과는 departure_route처럼 저장하지 않고 로그에도 남기지 않는다.
    """
    from datetime import timedelta

    from app.transit.route import straight_m
    from app.validator.engine import terminal_key

    trip = _load(deps, code)
    rides = trip_guide(deps, trip).return_rides
    if rides:
        from_terminal = rides[-1]["to_terminal"]
        origin = deps.terminal_points.get(terminal_key(from_terminal))
        depart = datetime.fromisoformat(rides[-1]["arrive_at"])
    else:
        from_terminal = depart = None
        seen = [s for s in trip.steps if s.arrived_at is not None and s.lat is not None and s.lng is not None]
        origin = (float(seen[-1].lat), float(seen[-1].lng)) if seen else None

    dest_name = why = None
    if query is not None:
        hit, why = (deps.route.find_place(query, trip.end_region) if deps.route is not None
                    else (None, "NO_KEY"))
        dest, dest_name = (hit.point, hit.name) if hit else (None, None)
    if why is not None:
        result = RouteResult.none("PLACE_NOT_FOUND" if why == "ORIGIN_NOT_FOUND" else why)
    elif origin is None:
        result = RouteResult.none("NO_COORDS" if rides else "NO_ORIGIN")
    elif straight_m(origin, dest) > config.rules()["departure_max_km"] * 1000:
        result = RouteResult.none("TOO_FAR")
    elif deps.route is None:
        result = RouteResult.none("NO_KEY")
    else:
        result = deps.route.find(origin, dest)

    # 떠나는 곳은 이미 아는 터미널이거나 도착한 장소라 가릴 이름이 없다
    body = serialize_route(trip.steps[-1], result, "FULL")
    del body["seq"]
    arrive = (depart + timedelta(minutes=result.total_minutes)
              if result.available and depart is not None and result.total_minutes is not None else None)
    body.update(dest_name=dest_name, from_terminal=from_terminal,
                depart_at=_iso(depart), arrive_at=_iso(arrive))
    return body


def summary(deps: TripDeps, code: str) -> dict:
    trip = _load(deps, code)
    if trip.status != "FINISHED" and now_kst() < trip.leave_last_place_by:
        raise ApiError("SUMMARY_NOT_READY", trip_ref(trip.share_code))
    return serialize_summary(trip)
