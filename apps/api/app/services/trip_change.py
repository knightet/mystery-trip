"""대화로 일정 바꾸기 (12/23, decisions.md '대화로 일정 바꾸기').

    chat:  여행자의 말 → AI가 바라는 것을 정리(ChatIntent) → 서버가 장소를 골라 검증 → 제안
    apply: 여행자가 '바꾸기'를 누르면 지금 시각으로 한 번 더 검증하고 남은 단계를 다시 쓴다

- AI는 장소를 고르지 않고, 숨긴 것을 보지도 않는다 (ChatView는 trips.serialize_chat_step으로만 만든다).
- 남은 일정만 검증한다: 마지막으로 도착한 장소에서 지금 떠나는 짧은 여행으로 보고 검증 엔진을 그대로 쓴다.
- 여행자의 글·AI의 한 문장·장소 이름·공유 코드는 로그와 DB에 남기지 않는다.
  검증 실패 문장(message_ko)에는 장소 이름이 있어 응답에도 로그에도 쓰지 않는다.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from agent_io import (
    Candidate,
    ChatIntent,
    ChatTurn,
    ChatView,
    GenerateRequest,
    MapPoint,
    PlanDraft,
    PlanStop,
    ValidationResult,
)

from app import config
from app.candidates import FOOD
from app.clock import KST, now_kst
from app.errors import ApiError
from app.repo.place_names import english_parts
from app.repo.places import PgPlaceRepo
from app.repo.trips import StepRecord, TripRecord
from app.services import trips
from app.services.cards import name_parts
from app.services.chat_text import RULES, say
from app.services.step_content import build_step_content, without_repeats
from app.services.tools import CourseTools, build_tools, current_snapshot
from app.services.trips import TripDeps, can_chat, distance_m, trip_ref
from app.validator import validate

log = logging.getLogger(__name__)

ChatFn = Callable[[ChatView], object]  # ChatIntent 또는 LLMError
AHEAD = ("OPEN", "LOCKED")


def load_chat_fn() -> ChatFn | None:
    try:
        from app.agent.chat import understand_chat  # A10
    except ImportError:
        return None
    return understand_chat


# ---------------------------------------------------------------- 남은 일정
@dataclass
class Rest:
    """바꾸기 전 남은 일정과, 새 안을 검증하는 데 필요한 것."""

    tools: CourseTools
    steps: list[StepRecord]  # 안 간 단계 (순서대로)
    stops: list[PlanStop]
    before: ValidationResult  # 지금 남은 일정을 검증한 결과. 늦었으면 떨어질 수도 있다
    origin: tuple[float, float]
    depart: datetime  # 마지막으로 도착한 장소를 떠나는 시각
    budget: int  # 남은 교통비 예산
    gap: timedelta  # 고른 도착 위치까지 가는 시간. 그 좌표는 저장하지 않아 다시 계산할 수 없다

    def check(self, stops: list[PlanStop]) -> ValidationResult:
        return _validate(self.tools, stops, self.budget)

    def leave_by(self, check: ValidationResult) -> datetime:
        return check.leave_last_place_by - self.gap

    def finish(self, check: ValidationResult) -> datetime:
        """마지막 장소를 떠나는 시각. 남은 곳이 없으면 지금 장소를 떠나는 시각."""
        return next((t.end_at for t in reversed(check.timeline) if t.kind == "STAY"), self.depart)

    def problem(self, check: ValidationResult) -> str | None:
        """통과하지 못한 까닭의 종류 (chat_text의 열쇠). 통과하면 None."""
        if not check.passed:
            # 늦어서 문도 닫혔으면 돌아가는 시간 쪽을 말한다 (RULES 순서)
            failed = {f.rule for f in check.failures}
            return next((key for rule, key in RULES.items() if rule in failed), "OTHER")
        return "RETURN" if self.finish(check) > self.leave_by(check) else None


def _validate(tools: CourseTools, stops: list[PlanStop], budget: int) -> ValidationResult:
    # 모두 뺀 안은 장소가 0곳이다. PlanDraft는 1곳부터라 검사 없이 만든다
    plan = PlanDraft.model_construct(region=tools.region, title="", stops=stops)
    data = replace(tools.data, notes=[],
                   request=tools.request.model_copy(update={"budget_per_person": budget}))
    return validate(plan, data)


def _ahead(trip: TripRecord) -> list[StepRecord]:
    return [s for s in trip.steps if s.status in AHEAD]


def _last_visited(trip: TripRecord) -> StepRecord:
    return [s for s in trip.steps if s.arrived_at is not None][-1]


def _depart(trip: TripRecord, now: datetime) -> datetime | None:
    """남은 일정을 시작하는 시각. 여행 날이 아니면(시험) 계획한 시각으로 본다."""
    last = _last_visited(trip)
    if now.date() != trip.trip_date:
        return last.planned_leave_at
    return max(now, last.planned_leave_at or now) if last.status == "ARRIVED" else now


def _reference(gen: dict, trip: TripRecord, request: GenerateRequest) -> tuple[ValidationResult, int]:
    """이미 쓴 교통비를 셀 기준: 마지막으로 바꾼 일정, 없으면 처음 코스의 검증 결과와 그때의 예산."""
    if trip.current_check:
        return ValidationResult.model_validate(trip.current_check["check"]), int(trip.current_check["budget"])
    return ValidationResult.model_validate(gen["checks"][trip.plan_index]), request.budget_per_person


def _stay_min(step: StepRecord, fallback: int) -> int:
    if step.planned_arrive_at is None or step.planned_leave_at is None:
        return fallback
    return max(1, round((step.planned_leave_at - step.planned_arrive_at).total_seconds() / 60))


def rest_of(deps: TripDeps, trip: TripRecord, now: datetime) -> Rest:
    gen = deps.trips.generation(trip.generation_id)
    last = _last_visited(trip)
    depart = _depart(trip, now)
    if gen is None or last.lat is None or last.lng is None or depart is None:
        raise ApiError("CHAT_NOT_READY", f"{trip_ref(trip.share_code)} 남은 일정을 계산할 수 없음")
    asked = GenerateRequest.model_validate(gen["request"])
    origin = (float(last.lat), float(last.lng))
    # 이미 타고 온 차는 빠지고, 돌아오는 차와 막차는 그대로 검사된다
    request = asked.model_copy(update={
        "start_region": trip.region, "start_point": MapPoint(lat=origin[0], lng=origin[1]),
        "end_point": None, "depart_after": depart})

    # 코스 만들기와 같이 메모리에 둔 장소를 쓴다 (DB를 다시 읽는 1~2초를 아낀다)
    snap = current_snapshot(None) if isinstance(deps.places, PgPlaceRepo) else deps.places
    travel = deps.travel
    if travel is None:
        from app.transit import build_travel_service

        travel = build_travel_service(snap, use_env=False)
    tools = build_tools(snap, request, region=trip.region, travel=travel)
    steps = _ahead(trip)
    # 이미 고른 장소는 오늘 후보가 아니어도(휴무 정보가 바뀌는 등) 장소 풀에 있는 것으로 본다
    tools.data.candidate_ids = {*(tools.data.candidate_ids or ()), *(s.place_id for s in steps)}

    low = _intensity(asked.intensity)["stay_min_low"]
    stops = [PlanStop(place_id=s.place_id, stay_min=_stay_min(s, low)) for s in steps]
    before = _validate(tools, stops, asked.budget_per_person)
    reference, budget = _reference(gen, trip, asked)
    spent = max(0, reference.cost.transit - before.cost.transit)
    return Rest(tools=tools, steps=steps, stops=stops, before=before, origin=origin, depart=depart,
                budget=max(budget - spent, before.cost.transit),
                gap=max(timedelta(0), before.leave_last_place_by - trip.leave_last_place_by))


def _intensity(code: str) -> dict:
    return next(r for r in config.load("intensity.json")["intensities"] if r["code"] == code)


# ---------------------------------------------------------------- 새 안 고르기
@dataclass
class Draft:
    """고른 안. problem이 있으면 고르지 못한 것이고 그 값은 답 문장의 열쇠(chat_text)다."""

    problem: str | None = None
    action: str = ""
    seq: int = 0
    stops: list[PlanStop] | None = None
    check: ValidationResult | None = None
    place_id: str | None = None  # 새 장소 (SWAP)


def _fits(c: Candidate, intent: ChatIntent) -> bool:
    if intent.indoor is not None and bool(c.indoor) != intent.indoor:
        return False
    if intent.want_categories and not set(intent.want_categories) & set(c.categories):
        return False
    if set(intent.avoid_categories) & set(c.categories):
        return False
    # 식당은 이용료가 0원이지만 밥값이 든다
    return not intent.free_only or (c.fee_adult == 0 and FOOD not in c.categories)


def swap(rest: Rest, trip: TripRecord, intent: ChatIntent, seen: list[str]) -> Draft:
    at = next((i for i, s in enumerate(rest.steps) if s.seq == intent.seq), 0)
    step = rest.steps[at]
    places = rest.tools.data.places
    used = {s.place_id for s in trip.steps}
    pool = [c for c in rest.tools.list_candidates(rest.tools.request) if c.place_id not in used]
    fresh = [c for c in pool if c.place_id not in seen]
    if not fresh:
        return Draft(problem="NO_MORE" if pool else "OTHER")

    was_food = step.place_id in places and FOOD in places[step.place_id].categories
    if was_food and not (intent.want_categories or intent.free_only or FOOD in intent.avoid_categories):
        fresh = [c for c in fresh if FOOD in c.categories]  # 말하지 않은 식사가 사라지지 않게
    extra_food = not was_food and FOOD not in intent.want_categories  # 청하지 않은 식당은 맨 뒤로

    prev = rest.steps[at - 1] if at else None
    here = (float(prev.lat), float(prev.lng)) if prev and prev.lat is not None else rest.origin
    near = {c.place_id: distance_m(*here, c.lat, c.lng) for c in fresh}
    now_far = distance_m(*here, float(step.lat), float(step.lng)) if step.lat is not None else None
    row = _intensity(rest.tools.request.intensity)
    beside = {c for i in (at - 1, at + 1) if 0 <= i < len(rest.steps)
              for c in places[rest.steps[i].place_id].categories[:1]}

    def order(c: Candidate) -> tuple:
        return (extra_food and FOOD in c.categories, near[c.place_id] if intent.nearer else 0)

    def first_fit(found: list[Candidate], reasons: Counter[str]) -> Draft | None:
        passed = []
        for c in sorted(found, key=order)[: config.rules()["chat_candidates_try"]]:
            stay = min(max(c.stay_min, row["stay_min_low"]), row["stay_min_high"])
            stops = [*rest.stops[:at], PlanStop(place_id=c.place_id, stay_min=stay), *rest.stops[at + 1:]]
            check = rest.check(stops)
            why = rest.problem(check)
            if why is None:
                passed.append((c, stops, check))
            else:
                reasons[why] += 1
        if not passed:
            return None
        # 앞뒤와 종류가 겹치지 않는 곳을 먼저, 그다음 일찍 끝나는 안
        c, stops, check = min(passed, key=lambda p: (
            *order(p[0]), p[0].categories[0] in beside, rest.finish(p[2])))
        return Draft(action="SWAP", seq=step.seq, stops=stops, check=check, place_id=c.place_id)

    asked = [c for c in fresh if _fits(c, intent)]
    if intent.nearer and now_far is not None:
        asked = [c for c in asked if near[c.place_id] < now_far]
    reasons: Counter[str] = Counter()
    got = first_fit(asked, reasons)
    if got is not None:
        return got
    has_wish = (intent.indoor is not None or intent.want_categories or intent.avoid_categories
                or intent.free_only or intent.nearer)
    if has_wish and first_fit(fresh, reasons) is not None:
        return Draft(problem="NO_MATCH")  # 조건을 몰래 빼고 제안하지 않는다
    if not fresh:
        return Draft(problem="NO_MORE" if seen else "OTHER")
    return Draft(problem=reasons.most_common(1)[0][0] if reasons else "OTHER")


def drop(rest: Rest, trip: TripRecord, intent: ChatIntent) -> Draft:
    if len(rest.steps) == 1 and rest.steps[0].status == "OPEN":
        return Draft(problem="LAST_ONE")
    places = rest.tools.data.places
    others = [s for s in rest.steps if FOOD not in places[s.place_id].categories]
    step = next((s for s in rest.steps if s.seq == intent.seq), None) or (others or rest.steps)[-1]
    stops = [p for p in rest.stops if p.place_id != step.place_id]
    check = rest.check(stops)
    return Draft(problem=rest.problem(check), action="DROP", seq=step.seq, stops=stops, check=check)


# ---------------------------------------------------------------- 말 알아듣기
def chat_view(trip: TripRecord, message: str, history: list[ChatTurn], lang: str) -> ChatView:
    steps = [trips.serialize_chat_step(s, trip.reveal_mode, lang) for s in _ahead(trip)]
    return ChatView(lang=lang, reveal_mode=trip.reveal_mode, steps=steps, history=history,
                    message=message)


def _understand(fn: ChatFn, view: ChatView) -> ChatIntent:
    timeout = config.rules()["chat_timeout_sec"]
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        got = pool.submit(fn, view).result(timeout=timeout)
    except FutureTimeout as e:
        raise ApiError("CHAT_UNAVAILABLE", f"{timeout}초 넘음") from e
    except Exception as e:  # 오류 문장에 여행자의 글이 섞일 수 있어 종류만, 원래 오류는 잇지 않는다
        raise ApiError("CHAT_UNAVAILABLE", type(e).__name__) from None
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    if not isinstance(got, ChatIntent):
        raise ApiError("CHAT_UNAVAILABLE", str(getattr(got, "kind", type(got).__name__)))
    return got


def _checked(intent: ChatIntent, ahead: list[StepRecord]) -> ChatIntent:
    """AI의 답을 서버도 다시 본다: 안 간 단계만, 켜진 카테고리만."""
    known = config.enabled_categories()
    if intent.kind == "CHANGE" and (intent.action is None or (
            intent.seq is not None and intent.seq not in {s.seq for s in ahead})):
        return ChatIntent(kind="UNCLEAR")
    return intent.model_copy(update={
        "want_categories": [c for c in intent.want_categories if c in known],
        "avoid_categories": [c for c in intent.avoid_categories if c in known]})


def _safe_echo(echo: str, deps: TripDeps, trip: TripRecord) -> str:
    """장소를 드러낼 수 있는 말이 하나라도 있으면 버린다."""
    echo = " ".join(echo.split())[: config.rules()["chat_echo_max_chars"]]
    if not echo:
        return ""
    snap = current_snapshot(None) if isinstance(deps.places, PgPlaceRepo) else deps.places
    words = {w for s in trip.steps for w in trips._hide_words(s)}
    for p in snap.places(region=trip.region, verified_only=False):
        words |= name_parts(p.name) | english_parts(p.name_en)
    low = echo.casefold()
    return "" if any(w.casefold() in low for w in words) else echo


# ---------------------------------------------------------------- 말하기 → 제안
def _pending(trip: TripRecord, now: datetime) -> dict | None:
    """아직 쓸 수 있는 제안."""
    p = trip.pending_change
    if not p or p["change_count"] != trip.change_count:
        return None
    ttl = timedelta(minutes=config.rules()["chat_proposal_ttl_min"])
    made = datetime.fromisoformat(p["created_at"])
    return p if made <= now <= made + ttl else None


def chat(deps: TripDeps, code: str, message: str, history: list[ChatTurn], lang: str | None = None) -> dict:
    """lang: 답할 언어. 없으면 여행을 만들 때의 언어다."""
    started, rules, ref = time.monotonic(), config.rules(), trip_ref(code)
    trip = trips._load(deps, code)
    if not can_chat(trip):
        raise ApiError("CHAT_NOT_READY", f"{ref} {trip.status}")
    lang = lang or trip.lang
    if deps.chat_fn is None:
        raise ApiError("CHAT_UNAVAILABLE", "app.agent.chat 없음")
    if trip.change_count >= rules["chat_change_max_per_trip"]:
        raise ApiError("CHAT_LIMIT", f"{ref} 바꾼 횟수")
    if not deps.trips.count_chat(trip, rules["chat_max_per_trip"]):  # AI를 부르기 전에 센다
        raise ApiError("CHAT_LIMIT", f"{ref} 말한 횟수")

    view = chat_view(trip, message, history, lang)
    intent = _checked(_understand(deps.chat_fn, view), _ahead(trip))
    echo = _safe_echo(intent.echo, deps, trip)

    def answer(kind: str, key: str, with_echo: str = "", proposal: dict | None = None, note: str = "",
               **values) -> dict:
        log.info("%s 대화 %s/%s → %s(%s) %.1f초", ref, intent.kind, intent.action, kind, key,
                 time.monotonic() - started)
        out = {"kind": kind, "message": " ".join(filter(None, [say(key, lang, with_echo, **values), note]))}
        return {**out, "proposal": proposal} if proposal else out

    if intent.kind == "UNCLEAR":
        return answer("ASK", "UNCLEAR", echo)
    if intent.kind != "CHANGE":
        return answer("CANNOT", intent.kind)

    now = now_kst()
    rest = rest_of(deps, trip, now)
    seen = list((_pending(trip, now) or {}).get("seen", []))
    draft = swap(rest, trip, intent, seen) if intent.action == "SWAP" else drop(rest, trip, intent)
    if draft.problem == "NO_MATCH":
        return answer("ASK", "NO_MATCH", echo)
    if draft.problem is not None:
        return answer("CANNOT", draft.problem, echo)

    home = trips.rides_home(deps, trip, draft.check)
    note = _ride_note(trips.trip_guide(deps, trip).return_rides, home, lang)
    pending = {"change_id": str(uuid.uuid4()), "change_count": trip.change_count,
               "created_at": now.isoformat(), "action": draft.action, "seq": draft.seq,
               "from_seq": rest.steps[0].seq, "stops": [s.model_dump() for s in draft.stops],
               "seen": [*seen, *([draft.place_id] if draft.place_id else [])],
               "rides": _ride_keys(home)}
    deps.trips.save_pending(trip, pending)
    place = rest.tools.data.places.get(draft.place_id) if draft.place_id else None
    card = trips.serialize_change({
        "change_id": pending["change_id"], "action": draft.action, "seq": draft.seq,
        "stops_before": len(trip.steps), "stops_after": len(trip.steps) - (draft.action == "DROP"),
        "finish_before": _iso(rest.finish(rest.before)), "finish_after": _iso(rest.finish(draft.check)),
        "leave_last_place_by": _iso(rest.leave_by(draft.check)),
        "fee_change": draft.check.cost.admission - rest.before.cost.admission,
        "expires_at": _iso(now + timedelta(minutes=rules["chat_proposal_ttl_min"])),
    }, place, trip.reveal_mode, lang)
    return answer("PROPOSAL", draft.action, echo, card, note, seq=draft.seq)


def _iso(at: datetime) -> str:
    return at.astimezone(KST).isoformat()


def _ride_keys(rides: list[dict]) -> list[list[str]]:
    """어느 차인지 (저장해 두고 적용할 때 견준다)."""
    return [[r["depart_at"], r["mode"], r["from_terminal"]] for r in rides]


def _ride_note(shown: list[dict], after: list[dict], lang: str) -> str:
    """여행 화면에 보이던 돌아오는 차(shown)와 달라지면 알리는 문장. 같거나 차가 없으면 빈 글.
    표 이야기는 인터넷으로 미리 살 수 있는 차일 때만 한다."""
    if not shown or _ride_keys(shown) == _ride_keys(after):
        return ""
    pairs = zip(shown, after, strict=False)
    was, now = next((p for p in pairs if _ride_keys([p[0]]) != _ride_keys([p[1]])), (None, None))
    if was and was["depart_at"] != now["depart_at"]:
        clock = {k: datetime.fromisoformat(r["depart_at"]).astimezone(KST).strftime("%H:%M")
                 for k, r in (("before", was), ("after", now))}
        note = say("RIDE", lang, **clock)
    else:  # 타는 곳이나 갈아타는 횟수만 달라졌다
        note = say("RIDE_OTHER", lang)
    return f"{note} {say('TICKET', lang)}" if any(r.get("booking_sites") for r in shown) else note


# ---------------------------------------------------------------- 적용
def apply(deps: TripDeps, code: str, change_id: str) -> dict:
    """제안을 지금 시각으로 다시 검증해 적용한다. 조금이라도 달라졌으면 CHANGE_GONE이고 여행은 그대로다."""
    ref, now = trip_ref(code), now_kst()
    trip = trips._load(deps, code)
    pending = _pending(trip, now)
    if pending is None or pending["change_id"] != change_id or not can_chat(trip):
        raise ApiError("CHANGE_GONE", f"{ref} 제안 없음")
    ahead = _ahead(trip)
    if ahead[0].seq != pending["from_seq"] or pending["seq"] not in {s.seq for s in ahead}:
        raise ApiError("CHANGE_GONE", f"{ref} 그사이 도착함")
    rest = rest_of(deps, trip, now)
    stops = [PlanStop.model_validate(s) for s in pending["stops"]]
    check = rest.check(stops)
    if (why := rest.problem(check)) is not None:
        raise ApiError("CHANGE_GONE", f"{ref} 다시 검증 실패 {why}")
    home = _ride_keys(trips.rides_home(deps, trip, check))
    if pending.get("rides", home) != home:  # 알려 준 차와 다르면 다시 묻게 한다
        raise ApiError("CHANGE_GONE", f"{ref} 그사이 돌아오는 차가 달라짐")

    steps = _new_steps(deps, trip, rest, stops, check, now)
    done = deps.trips.replace_rest(
        trip, change_id=change_id, ahead=ahead, steps=steps,
        current_check={"check": check.model_dump(mode="json"), "budget": rest.budget},
        leave_last_place_by=rest.leave_by(check), return_alert_at=check.return_alert_at - rest.gap)
    if not done:
        raise ApiError("CHANGE_GONE", f"{ref} 동시에 바뀜")
    log.info("%s 일정 바꿈 %s 남은 단계 %d → %d", ref, pending["action"], len(ahead), len(steps))
    return trips.get_trip(deps, code)


def _new_steps(deps: TripDeps, trip: TripRecord, rest: Rest, stops: list[PlanStop],
               check: ValidationResult, now: datetime) -> list[StepRecord]:
    """남은 단계를 이어지는 번호로 다시 만든다. 태그·미션은 새 장소에만, 남는 장소와 안 겹치게 만든다."""
    old = {s.place_id: s for s in rest.steps}
    new = [rest.tools.data.places[s.place_id] for s in stops if s.place_id not in old]
    content = build_step_content(new, trip.male_count + trip.female_count, trip.lang, deps.tags_fn,
                                 timeout=config.rules()["chat_tags_timeout_sec"]) if new else []
    staying = {s.place_id for s in stops}
    kept = [m for s in trip.steps if s.status not in AHEAD or s.place_id in staying for m in s.missions]
    content = without_repeats(content, new, kept, trip.lang)
    made = {p.id: StepRecord(
        seq=0, place_id=p.id, status="LOCKED", planned_arrive_at=None, planned_leave_at=None, tags=tags,
        missions=missions, name=p.name, category=p.categories[0], lat=p.lat, lng=p.lng,
        alight_stop=p.nearest_stop, kakao_place_url=p.kakao_place_url, name_en=p.name_en,
        photo_url=p.photo_url)
        for p, (tags, missions) in zip(new, content, strict=True)}
    stays = {t.place_id: t for t in check.timeline if t.kind == "STAY"}
    first = rest.steps[0]
    out = []
    for i, stop in enumerate(stops):
        opened = i == 0 and first.status == "OPEN"
        base = old.get(stop.place_id) or made[stop.place_id]
        out.append(replace(
            base, seq=first.seq + i, status="OPEN" if opened else "LOCKED",
            opened_at=(base.opened_at or now) if opened else None,
            planned_arrive_at=stays[stop.place_id].start_at, planned_leave_at=stays[stop.place_id].end_at))
    return out
