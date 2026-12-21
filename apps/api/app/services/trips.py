"""여행 진행 (B9): 만들기 → 조회 → 도착 → 미션·건너뛰기 → 앞당기기 → 요약.

숨김 규칙 (reveal-rules 스킬, 12/20 안건 3 기본안 ②):
- LOCKED: seq·status만 (이름·좌표·하차 정류장·태그·미션 키 없음)
- OPEN: 태그·도착 예정 시각·좌표·탈 버스 번호만 (이름·하차 정류장·미션 키 없음)
- ARRIVED / DONE / SKIPPED: 이름·하차 정류장·카카오 링크·미션까지
단계 숨김은 serialize_public_step 한 곳에서만 한다. 요약은 끝났거나 leave_last_place_by가 지난 뒤에만.
사용자 위치는 반경 안인지만 보고 버린다 (저장·로그 안 함).
사진은 판정에만 쓰고 버린다 (B9-1, app/services/photo.py).
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import secrets
from dataclasses import dataclass, field
from datetime import date, datetime

from agent_io import PlanDraft, ValidationResult

from app import config
from app.clock import KST, now_kst
from app.errors import ApiError
from app.repo.places import PlaceRepo
from app.repo.trips import ShareCodeTaken, StepRecord, TripRecord, TripRepo
from app.services.bus_numbers import bus_numbers
from app.services.cards import outbound_bus, return_bus
from app.services.photo import JudgeFn, Photo, judge
from app.services.step_content import TagsFn, build_step_content
from app.transit.service import is_terminal, terminal_name
from app.validator.loader import IN, OUT, pick_route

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


def _iso(dt: datetime | None) -> str | None:
    return dt.astimezone(KST).isoformat() if dt is not None else None


# ---------------------------------------------------------------- 직렬화 (숨김은 여기서만)
def serialize_public_step(s: StepRecord, move: dict | None = None) -> dict:
    """move: 이 단계까지 가는 방법 (계약 StepMove). 열린 단계에만 넣는다."""
    if s.status == "LOCKED":
        return {"seq": s.seq, "status": "LOCKED"}
    out = {"seq": s.seq, "status": s.status, "tags": list(s.tags),
           "planned_arrive_at": _iso(s.planned_arrive_at)}
    if s.status == "OPEN":
        out.update(lat=s.lat, lng=s.lng)  # 안건 3 기본안 ②: 열린 단계는 좌표
        # B9-2 ②': 탈 버스 번호만 (하차 정류장 이름·거리·주소는 도착 전 숨김)
        out["bus_numbers"] = bus_numbers(s.alight_stop, s.name)
        out["move"] = move  # 출발점은 이미 공개된 이름(터미널·앞 장소)뿐. 목적지 이름·정류장 없음
        return out
    out.update(
        name=s.name, lat=s.lat, lng=s.lng, alight_stop=s.alight_stop, kakao_place_url=s.kakao_place_url,
        missions=[{k: m[k] for k in ("mission_id", "type", "prompt", "skippable")} for m in s.missions],
        mission_result=s.mission_result, arrived_at=_iso(s.arrived_at),
    )
    return out


def _times(t: TripRecord) -> dict:
    return {"leave_last_place_by": _iso(t.leave_last_place_by), "return_alert_at": _iso(t.return_alert_at)}


@dataclass
class TripGuide:
    """출발·이동·귀가 안내 (계약 TripPublic.outbound_bus·return_bus, TripStepOpen.move). 모두 화면 안내용."""

    outbound_bus: dict | None = None
    return_bus: dict | None = None
    moves: dict[str, dict] = field(default_factory=dict)  # place_id → StepMove


def serialize_trip(t: TripRecord, guide: TripGuide | None = None) -> dict:
    """guide: trip_guide로 구한다. 없으면 안내 칸은 모두 null."""
    g = guide or TripGuide()
    steps = [serialize_public_step(s, g.moves.get(s.place_id)) for s in t.steps]
    return {"share_code": t.share_code, "trip_date": t.trip_date.isoformat(), "reveal_mode": t.reveal_mode,
            "region": t.region, "status": t.status, "current_seq": t.current_seq, "stamps": t.stamps,
            "steps": steps, **_times(t), "outbound_bus": g.outbound_bus, "return_bus": g.return_bus}


def step_moves(check: ValidationResult, trip: TripRecord) -> dict[str, dict]:
    """코스 검증 때 잡은 이동 구간 → 장소별 '여기까지 가는 방법'. 출발점 이름은 터미널 또는 앞 장소."""
    names = {s.place_id: s.name for s in trip.steps}
    moves: dict[str, dict] = {}
    for t in check.timeline:
        if t.kind != "MOVE" or t.to_id not in names or t.to_id in moves or t.from_id == t.to_id:
            continue
        if is_terminal(t.from_id or ""):
            label = terminal_name(t.from_id)
        elif t.from_id in names:
            label = names[t.from_id]
        else:
            continue
        minutes = max(0, int((t.end_at - t.start_at).total_seconds() // 60))
        moves[t.to_id] = {"from_label": label, "mode": t.mode or "이동", "minutes": minutes,
                          "is_estimate": t.is_estimate}
    return moves


def _move_for(deps: TripDeps, trip: TripRecord, step: StepRecord) -> dict | None:
    """새로 열린 단계 하나의 이동 안내 (미션 응답 next_step이 GET 여행 응답과 같게)."""
    if step.status != "OPEN":
        return None
    return trip_guide(deps, trip).moves.get(step.place_id)


def trip_guide(deps: TripDeps, trip: TripRecord, check: ValidationResult | None = None) -> TripGuide:
    """고른 카드의 검증 결과(카드와 같은 차·같은 이동)와 지역 교통편으로 안내를 만든다.

    check가 없으면 여행을 만든 코스 기록(generation)에서 읽는다.
    화면 안내용 칸이라 읽다 실패해도 여행 응답은 막지 않고 빈 안내로 둔다.
    """
    try:
        if check is None:
            checks = (deps.trips.generation(trip.generation_id) or {}).get("checks") or []
            if trip.plan_index >= len(checks):
                return TripGuide()
            check = ValidationResult.model_validate(checks[trip.plan_index])
        routes = deps.places.transit_routes(trip.region)
        return TripGuide(outbound_bus=outbound_bus(check, pick_route(routes, OUT)),
                         return_bus=return_bus(check, pick_route(routes, IN)), moves=step_moves(check, trip))
    except Exception:  # noqa: BLE001 — 안내 칸 때문에 여행 조회가 깨지면 안 된다
        log.warning("이동 안내를 만들지 못함 %s", trip_ref(trip.share_code), exc_info=True)
        return TripGuide()



def serialize_summary(t: TripRecord) -> dict:
    steps = [{"seq": s.seq, "status": s.status, "name": s.name, "category": s.category, "tags": list(s.tags),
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
    content = build_step_content(places, party, request.get("lang", "ko"), deps.tags_fn)

    now = now_kst()
    steps = []
    for seq, (place, (tags, missions)) in enumerate(zip(places, content, strict=True), 1):
        stay = stays.get(place.id)
        steps.append(StepRecord(
            seq=seq, place_id=place.id, status="OPEN" if seq == 1 else "LOCKED",
            planned_arrive_at=stay.start_at if stay else None, planned_leave_at=stay.end_at if stay else None,
            tags=tags, missions=missions, name=place.name, category=place.categories[0], lat=place.lat,
            lng=place.lng, alight_stop=place.nearest_stop, kakao_place_url=place.kakao_place_url,
            opened_at=now if seq == 1 else None))
    trip = TripRecord(
        share_code="", generation_id=str(generation_id), plan_index=plan_index, reveal_mode=reveal_mode,
        trip_date=date.fromisoformat(str(request["trip_date"])), male_count=int(request["male_count"]),
        female_count=int(request["female_count"]), region=gen.get("region") or plan.region,
        status="IN_PROGRESS", current_seq=1, leave_last_place_by=check.leave_last_place_by,
        return_alert_at=check.return_alert_at, steps=steps)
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
        return {"step": serialize_public_step(step), **_times(trip)}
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
    return {"step": serialize_public_step(step), **_times(trip)}


# ---------------------------------------------------------------- 미션
def _variants(answer: str) -> set[str]:
    """'으뜸(첫째)' → 으뜸(첫째)·으뜸·첫째, '사마왕, 무령왕' → 각각. 비교는 _norm으로."""
    out = set()
    for piece in [answer, *re.split(r"[,/]", answer)]:
        out.add(piece)
        out.add(re.sub(r"\(.*?\)", "", piece))
        out.update(re.findall(r"\((.*?)\)", piece))
    return {_norm(v) for v in out if _norm(v)}


def _norm(s: str) -> str:
    """공백·대소문자 무시 (계약 MissionRequest.answer). 끝의 '년'도 무시 (1937 = 1937년)."""
    s = re.sub(r"\s+", "", s).casefold()
    return s[:-1] if s.endswith("년") and len(s) > 1 else s


def is_correct(answer: str, accepted: list[str]) -> bool:
    got = _norm(answer)
    return bool(got) and any(got in _variants(a) for a in accepted)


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
        result = "PASSED" if is_correct(answer, mission["accepted_answers"]) else "FAILED"
        if result == "FAILED":
            explanation = f"정답: {mission['accepted_answers'][0]}"
    else:  # 찾기·기록·구매·체험·게임, 정답 없는 퀴즈: 완료 표시
        result = "PASSED"

    now = now_kst()
    step.mission_result, step.stamp, step.completed_at = result, result == "PASSED", now
    step.status = "SKIPPED" if result == "SKIPPED" else "DONE"
    nxt = _open_next(trip, step, now)
    deps.trips.update(trip)
    return {"result": result, "stamp": step.stamp, "explanation": explanation,
            "step": serialize_public_step(step),
            "next_step": None if nxt is None else serialize_public_step(nxt, _move_for(deps, trip, nxt)),
            **_times(trip)}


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


def summary(deps: TripDeps, code: str) -> dict:
    trip = _load(deps, code)
    if trip.status != "FINISHED" and now_kst() < trip.leave_last_place_by:
        raise ApiError("SUMMARY_NOT_READY", trip_ref(trip.share_code))
    return serialize_summary(trip)
