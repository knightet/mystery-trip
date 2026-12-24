"""POST /courses/generate 흐름 (B7).

도착 가능 판정(app/reachability.py: 못 가는 지역은 빼고, 가기 힘든 지역은 장소 수를 줄인다)
→ build_tools → 파이프라인 run_generation(request, tools, deadline_sec=남은 시간) (generate_timeout_sec 안에)
→ 통과한 코스를 서버가 한 번 더 검증
→ 모자라면 예시 코스(fallback_ready) 중 그날 통과하는 것으로 채움 (fallback=true).
  다른 코스와 장소가 많이 겹치는 것은 뒤로 미루고, 그것밖에 없을 때만 쓴다
AI는 ai_wait_sec까지만 기다린다. 그때까지 못 채운 모자는 미리 찾아 둔 규칙 조합기 코스로 채운다.
모자 3개의 지역은 card_regions가 정한다 (늘 서로 다른 지역. 갈 수 있는 지역이 3곳보다 적을 때만 겹친다).
→ 같은 지역 묶음마다 위를 한 번씩, 묶음들은 동시에. 묶음이 모자라면 아직 안 쓴 다음 지역으로
  그 묶음을 다시 (시간 안에서). 파이프라인이 plan_count를 받으면 묶음에 필요한 코스 수를 넘긴다.
→ serialize_card → generations 기록.
예시 코스 대체는 여기서만 한다 (파이프라인 A4는 하지 않는다, contract_draft 4-6).
AI 파이프라인(generate_courses)은 같은 모듈의 run_generation()으로 부른다.
남은 시간을 넘겨 파이프라인이 스스로 라운드를 멈추고,
돌려준 기록(GenerationLog)의 prompt_version·seed·model을 generations에 남긴다.
"""

from __future__ import annotations

import inspect
import json
import logging
import os
import sys
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field, replace
from datetime import datetime
from functools import partial
from typing import Any, Protocol

from agent_io import GenerateRequest, PlanDraft, PlanResult, PlanStop

from app import config
from app.candidates import FOOD, NoRegionAvailable, card_regions, region_order
from app.clock import KST
from app.errors import ApiError
from app.reachability import Reach, judge, levels, stretch
from app.repo.examples import ExampleRepo
from app.services.ahead import ContentAhead
from app.services.cards import serialize_card
from app.services.redraw import Shown, food_ids, read_shown, without
from app.services.step_content import TagsFn, build_step_content
from app.services.tools import CourseTools, build_tools, current_snapshot
from app.timetable import ride_window
from app.validator.engine import TravelFn, earliest_departure, latest_arrival
from app.validator.rides import HUB, plan_rides

log = logging.getLogger(__name__)

Pipeline = Callable[[GenerateRequest, CourseTools], PlanResult]
CARD_COUNT = 3  # 계약 GenerateResponse.cards minItems = maxItems = 3
SPARE_REGIONS = 2  # 모자 지역이 안 될 때 바꿔 볼 지역 수. 더 찾아도 AI를 기다리는 시간 안에 다 못 해 본다
WIDE_REGIONS = 8  # 코스가 모자랄 때 넓게 찾아볼 지역 수와 시간(초). 작업량 상한이라 규칙 값이 아니다
WIDE_SEC = 6.0


# ---------------------------------------------------------------- generations 기록
class GenerationStore(Protocol):
    def save(self, row: dict) -> str: ...
    def load(self, generation_id: str) -> dict | None: ...


@dataclass
class MemoryGenerationStore:
    rows: dict[str, dict] = field(default_factory=dict)

    def save(self, row: dict) -> str:
        gid = str(uuid.uuid4())
        self.rows[gid] = row
        return gid

    def load(self, generation_id: str) -> dict | None:
        return self.rows.get(generation_id)


class PgGenerationStore:
    COLS = ("request", "region", "candidates", "plans", "checks", "attempts", "fallback", "model",
            "prompt_version", "seed", "duration_ms", "error_code")
    JSON_COLS = {"request", "candidates", "plans", "checks"}

    def __init__(self, connect=None):
        from app.db import connect as default_connect

        self._connect = connect or default_connect

    def save(self, row: dict) -> str:
        from psycopg.types.json import Jsonb

        vals = [Jsonb(row.get(c)) if c in self.JSON_COLS and row.get(c) is not None else row.get(c)
                for c in self.COLS]
        with self._connect() as conn:
            cols, marks = ", ".join(self.COLS), ", ".join(["%s"] * len(self.COLS))
            sql = f"insert into generations ({cols}) values ({marks}) returning id"
            got = conn.execute(sql, vals).fetchone()
            conn.commit()
        return str(got["id"])

    def load(self, generation_id: str) -> dict | None:
        with self._connect() as conn:
            return conn.execute("select request, plans from generations where id = %s",
                                [generation_id]).fetchone()


# ---------------------------------------------------------------- 파이프라인 고르기
def llm_configured() -> bool:
    """실제 LLM을 쓸 준비가 됐나: LLM_MODEL(가짜 'fake' 아님)과 LLM_API_KEY가 둘 다 있다."""
    model = os.getenv("LLM_MODEL", "").strip()
    return bool(model) and model != "fake" and bool(os.getenv("LLM_API_KEY", "").strip())


def load_pipeline() -> tuple[Pipeline, str]:
    """소영 님 app.agent.pipeline.generate_courses가 있고 LLM 설정이 있으면 그것, 아니면 임시 조합기.

    안전장치: 파이프라인 코드가 들어와도 LLM 키·모델이 없으면 AI가 코스를 못 만들어
    예시 코스·NO_COURSE만 나간다. 그래서 키가 들어오기 전까지는 임시 조합기를 쓴다.
    """
    if not llm_configured():
        from app.services.stub_planner import stub_generate_courses

        return stub_generate_courses, "stub"
    try:
        from app.agent.pipeline import generate_courses  # type: ignore[import-not-found]

        return generate_courses, "agent"
    except ImportError as e:
        from app.services.stub_planner import stub_generate_courses

        if getattr(e, "name", "") not in ("app.agent", "app.agent.pipeline"):
            log.warning("app.agent.pipeline을 불러오지 못해 임시 조합기를 씁니다: %s", e)
        return stub_generate_courses, "stub"


def _accepts(fn: Callable, name: str) -> bool:
    try:
        params = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(p.name == name or p.kind is inspect.Parameter.VAR_KEYWORD for p in params)


def _call_pipeline(deps: GenerateDeps, request: GenerateRequest, tools: CourseTools, remaining: float,
                   need: int = CARD_COUNT, ready: list[PlanDraft] | None = None):
    """AI 파이프라인이면 같은 모듈의 run_generation(로그·시간 제한 포함)을 부르고, 아니면 그대로 부른다.

    run_generation은 GenerationRun(result, log)을 돌려준다. 남은 시간을 deadline_sec로 넘겨
    파이프라인이 시간 안에 끝날 라운드만 돌게 한다. run_generation이 plan_count를 받으면
    그 지역에 필요한 코스 수(need)를 넘긴다 (A '필요한 개수만 만들기'). ready를 받으면 그 지역에서
    찾아 둔 코스도 넘긴다 (AI 코스가 떨어지면 다시 묻지 않고 그 코스를 쓴다).
    """
    if deps.pipeline_name == "agent":
        module = sys.modules.get(getattr(deps.pipeline, "__module__", "") or "")
        run = getattr(module, "run_generation", None)
        if run is not None:
            extra = {"plan_count": need} if _accepts(run, "plan_count") else {}
            if ready and _accepts(run, "ready"):
                extra["ready"] = ready
            return run(request, tools, deadline_sec=remaining, **extra)
    return deps.pipeline(request, tools)


@dataclass
class GenerateDeps:
    conn: Any  # build_tools에 넘김: psycopg 연결, PlaceRepo, 또는 None(.env의 DB)
    examples: ExampleRepo
    store: GenerationStore
    pipeline: Pipeline
    pipeline_name: str = "agent"
    travel: TravelFn | None = None
    timeout_sec: float | None = None  # None이면 rules.json generate_timeout_sec
    tags_fn: TagsFn | None = None  # ahead와 함께 있으면 카드마다 태그·미션을 미리 만든다
    ahead: ContentAhead | None = None


def _check_request(request: GenerateRequest) -> None:
    start, end = request.depart_after.astimezone(KST), request.return_by.astimezone(KST)
    if end <= start:
        raise ApiError("VALIDATION_ERROR", "return_by <= depart_after")
    if start.date() != request.trip_date:
        raise ApiError("VALIDATION_ERROR", "depart_after 날짜가 trip_date와 다름")
    known = config.start_regions()
    if request.start_region not in known or request.end_region not in known:
        raise ApiError("VALIDATION_ERROR", "start_region·end_region이 config/regions.json에 없음")


def _record_request(request: GenerateRequest) -> dict:
    """generations에 남길 요청. 고른 출발·도착 위치의 좌표는 뺀다 (사용자 위치 저장 금지, AGENTS.md)."""
    return json.loads(request.model_dump_json(exclude={"start_point", "end_point"}))


def _round_trip_from_hub(request: GenerateRequest) -> bool:
    """예전과 같은 요청: 대전에서 떠나 대전으로, 위치는 고르지 않음."""
    if request.start_point or request.end_point:
        return False
    return request.start_region == request.end_region == HUB


def _fitted(request: GenerateRequest, reach: Reach) -> GenerateRequest:
    """그 지역에 맞춘 조건. 가기 힘든 지역이면 장소 수가 적은 강도로 바꾼다. 날짜·시간·예산은 그대로다."""
    return request.model_copy(update={"intensity": reach.intensity})


@dataclass
class Options:
    """갈 수 있는 지역과 판정, 지역마다 규칙 조합기가 찾아 둔 코스 (검증 통과). 순서는 모자에 쓸 순서."""

    reach: dict[str, Reach] = field(default_factory=dict)
    ready: dict[str, list[PlanDraft]] = field(default_factory=dict)
    skip: dict[str, frozenset[str]] = field(default_factory=dict)  # 다시 뽑기: 이미 보여 줘서 뺀 장소


def _reachable(deps: GenerateDeps, request: GenerateRequest, snap, regions: list[str],
               shown: Shown | None = None) -> Options:
    """그날 다녀올 수 있는 지역. 판정 절차는 app/reachability.py.

    될 수 없는 지역을 AI에 맡겨 시간을 쓰지 않게, 그중 규칙 조합기로 코스가 하나라도 나오는 지역만 남긴다.
    모자마다 지역이 달라서 한 지역에 하나면 된다. 모자와 바꿔 볼 지역만큼 찾으면 멈춘다.
    모자보다 적으면 시간이 모자란다고 어림해서 뺀 지역도 규칙 조합기로 확인해 되는 곳을 더한다
    (12/23: 서울 09:30~19:00에 부여·영동·청주가 되는데도 제천만 셋 나왔다).
    그래도 적으면 모자를 둘 넘게 맡는 첫 자리에 코스가 많은 지역을 둔다.
    일정에 비해 먼 지역(Reach.far)은 가까운 지역만으로 모자 수만큼 안 될 때만 가까운 순서로 더한다.
    그래도 서로 다른 지역이 모자라면, 갈 수 있는데 코스를 못 찾은 지역을 넓게 찾아본다
    (12/24: 서울 09:30~19:00에 예산이 되는데도 제천 2개·부여 1개만 나왔다).
    모자를 다 채울 코스가 없으면 _look_harder가 단계를 낮춰 가며 더 찾는다. 그래도 없으면 비어 있다.

    다시 뽑기(shown)면 아직 안 보여 준 지역을 먼저 쓰고, 보여 준 지역은 보여 준 장소를 빼고 찾는다.
    안 보여 준 지역이 모자 수만큼 될 때까지는 일정에 비해 먼 지역도 본다."""
    from app.services.stub_planner import stub_generate_courses, wide_courses

    shown = shown or Shown()
    regions = sorted(regions, key=shown.times)  # 같은 횟수면 앞 순서 그대로
    passed: dict[str, Reach] = {}
    tight: dict[str, tuple[Reach, CourseTools]] = {}
    far: dict[str, tuple[Reach, CourseTools]] = {}
    out = Options()

    missed: dict[str, tuple[Reach, CourseTools]] = {}  # 갈 수는 있는데 규칙 조합기로 코스를 못 찾은 지역

    def confirm(region: str, reach: Reach, tools: CourseTools, wide: bool = False) -> None:
        fitted = _fitted(request, reach)
        for skip in shown.skips(region, food_ids(tools)) if shown.times(region) else [frozenset()]:
            left = without(replace(tools, request=fitted), skip)
            plans = stub_generate_courses(fitted, left).plans
            if not plans and (wide or skip):
                plans = wide_courses(fitted, left, CARD_COUNT)[:CARD_COUNT]
            if plans:
                out.reach[region], out.ready[region], out.skip[region] = reach, plans, skip
                return
        missed[region] = (reach, tools)

    def enough(region: str) -> bool:
        """이 지역은 더 안 봐도 되나. 다시 뽑기면 안 보여 준 지역끼리만 세고, 보여 준 지역은 모두 센다."""
        have = out.reach if shown.times(region) else [r for r in out.reach if not shown.times(r)]
        return len(have) >= CARD_COUNT

    for region in regions:
        if len(out.reach) >= CARD_COUNT + SPARE_REGIONS:
            break
        rides = plan_rides(snap.transit_routes, request.start_region, region, request.end_region,
                           snap.direct_routes)
        tools = build_tools(snap, request, region=region, travel=deps.travel)
        reach = judge(tools.data, rides.complete)
        log.info("도착 판정: %s %s %s", region, reach.grade, reach.reason_ko)
        again = reach if reach.ok else stretch(reach, request.intensity)
        if again is None:
            continue
        if again.far:
            far[region] = (again, tools)
        elif reach.ok:
            passed[region] = reach
            confirm(region, reach, tools)
        else:
            tight[region] = (again, tools)
    for region, (reach, tools) in tight.items():
        if enough(region):
            break
        confirm(region, reach, tools)
    for region in sorted(far, key=lambda r: (shown.times(r), far[r][0].ride_min)):
        if enough(region):
            break
        confirm(region, *far[region])
    started = time.monotonic()
    for region, (reach, tools) in sorted(missed.items(), key=lambda x: shown.times(x[0])):
        if enough(region) or time.monotonic() - started > WIDE_SEC:
            break
        confirm(region, reach, tools, wide=True)
    if sum(len(p) for p in out.ready.values()) < CARD_COUNT:
        _look_harder(request, {**{r: (x, None) for r, x in passed.items()}, **tight, **far}, out, snap, deps)
    first_takes = CARD_COUNT - len(out.reach) + 1  # 지역이 모자라면 첫 지역이 남는 모자를 다 맡는다

    def order(r: str) -> tuple:
        if first_takes <= 1:
            return (shown.times(r),)
        return len(out.ready[r]) < first_takes, shown.times(r), -len(out.ready[r])

    out.reach = {r: out.reach[r] for r in sorted(out.reach, key=order)}  # 같으면 앞 순서 그대로
    return out


def _look_harder(request: GenerateRequest, regions: dict, out: Options, snap, deps: GenerateDeps) -> None:
    """모자 3개를 채울 코스가 모자랄 때 (짧은 일정): 단계마다 넓게 찾고, 안 되면 다음 단계로 넘어간다.

    고른 강도 → 장소를 하나씩 줄인 강도. 되는 코스가 가장 많은 강도를 쓰고, 3개를 채우면 멈춘다.
    평소 방법으로 3개가 안 나오는 일정은 AI도 거의 못 채우므로, 기다리지 않고(tight) 찾아 둔 코스를 바로 쓴다
    (12/23: 세종 13:00~18:00은 코스를 6개 찾아 두고도 AI를 20초 기다렸다)."""
    from app.services.stub_planner import wide_courses

    # 차를 타지 않는 지역, 현지 시간이 긴 지역부터
    order = sorted(regions, key=lambda r: -(regions[r][0].local_min or 24 * 60))
    started = time.monotonic()
    out.reach = {r: replace(x, tight=True) for r, x in out.reach.items()}
    for region in order[:WIDE_REGIONS]:
        reach, tools = regions[region]
        tools = tools or build_tools(snap, request, region=region, travel=deps.travel)

        def search(code: str, tools: CourseTools = tools) -> list[PlanDraft]:
            fitted = request.model_copy(update={"intensity": code})
            return wide_courses(fitted, replace(tools, request=fitted), CARD_COUNT)

        *heavier, lightest = levels(reach.intensity)
        light = search(lightest["code"])
        if not light:  # 가장 가벼운 강도도 안 되면 장소가 더 많은 강도는 볼 것도 없다
            heavier = []
        for row in [*heavier, lightest]:
            have = out.ready.get(region, [])
            if len(have) >= CARD_COUNT or time.monotonic() - started > WIDE_SEC:
                break
            found = light if row is lightest else search(row["code"])
            if len(found) > len(have):
                out.reach[region] = replace(reach, intensity=row["code"], tight=True,
                                            grade=reach.grade if row["code"] == reach.intensity else "HARD",
                                            fewer_stops=row["code"] != request.intensity)
                out.ready[region], out.skip[region] = found, frozenset()
        if sum(len(p) for p in out.ready.values()) >= CARD_COUNT or time.monotonic() - started > WIDE_SEC:
            return


def _prepare(deps: GenerateDeps, gid: str, request: GenerateRequest, plans: list, places: dict) -> None:
    """카드마다 태그·미션을 뒤에서 만들기 시작한다 (services/ahead.py). 응답은 기다리지 않는다."""
    if deps.ahead is None or deps.tags_fn is None:
        return
    party = request.male_count + request.female_count
    for i, plan in enumerate(plans):
        stops = [places[s.place_id] for s in plan.stops]
        deps.ahead.start(gid, i, partial(build_step_content, stops, party, request.lang, deps.tags_fn))


def _window(data) -> tuple[datetime, datetime]:
    """코스 지역으로 가는 차의 출발 ~ 코스 지역에서 오는 차의 도착."""
    return ride_window(earliest_departure(data), latest_arrival(data), data.outbound, data.inbound)


def _run_pipeline(deps: GenerateDeps, request: GenerateRequest, tools: CourseTools,
                  wait: float, deadline: float, need: int = CARD_COUNT,
                  ready: list[PlanDraft] | None = None) -> tuple[PlanResult, Any]:
    """(PlanResult, 파이프라인 기록 또는 None). 여기서는 wait초까지만 기다린다.

    파이프라인에는 전체 제한까지 남은 시간(deadline)을 알린다. wait를 알리면 카드 제목을 쓸 시간이 모자란다고
    보고 제목을 만들지 않는다 (12/23: 코스를 5초에 골라도 제목이 모두 기본 문구였다)."""
    pool = ThreadPoolExecutor(max_workers=1)
    fut = pool.submit(_call_pipeline, deps, request, tools, max(deadline, 0.001), need, ready)
    try:
        out = fut.result(timeout=max(wait, 0.001))
    except FutureTimeout:
        raise
    except Exception:  # 파이프라인 오류는 예시 코스로 채운다 (로그만)
        log.exception("파이프라인(%s) 실패 — 예시 코스로 채웁니다", deps.pipeline_name)
        return PlanResult(ok=False, plans=[], attempts=1), None
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    if isinstance(out, PlanResult):
        return out, None
    return out.result, getattr(out, "log", None)


def _record_log(row: dict, glog: Any) -> None:
    """파이프라인 기록에서 generations 칸에 들어가는 것만 옮기고, 나머지는 로그로 남긴다."""
    if glog is None:
        return
    for col in ("model", "prompt_version", "seed"):
        if getattr(glog, col, None) is not None:
            row[col] = getattr(glog, col)
    reason = getattr(glog, "reason", None)
    notes = getattr(glog, "replan_notes", None) or []
    if reason or notes:
        log.info("파이프라인 기록: reason=%s %s llm_calls=%s replan=%s", reason,
                 getattr(glog, "reason_ko", None) or "", getattr(glog, "llm_calls", None), notes)


def _plan_key(plan: PlanDraft) -> frozenset[str]:
    """같은 코스인지 볼 때 쓰는 값: 장소 묶음 (순서는 상관없다)."""
    return frozenset(s.place_id for s in plan.stops)


def _too_alike(plan: PlanDraft, others: list[PlanDraft], food: set[str]) -> bool:
    """AI 파이프라인과 같은 기준 (docs/decisions.md '코스 겹침'): 한 코스와 max_overlap_ratio 넘게 겹치거나,
    식당(맛집·카페)이 아닌 같은 장소가 코스 3개 모두에 들어간다."""
    ids, taken = _plan_key(plan), [_plan_key(o) for o in others]
    if any(len(ids & t) / max(1, min(len(ids), len(t))) > config.rules()["max_overlap_ratio"] for t in taken):
        return True
    return len(taken) == CARD_COUNT - 1 and bool(ids.intersection(*taken) - food)


def _pick(tools: CourseTools, plans: list[PlanDraft], picked: list, seen: set,
          limit: int = CARD_COUNT, apart_from: list[PlanDraft] | None = None, tidy: bool = False) -> None:
    """서버가 한 번 더 검증해 통과한 것만, 같은 장소 묶음은 한 번만 (limit개까지).
    apart_from(다른 모자의 코스)을 주면 그 코스들이나 여기서 고른 코스와 많이 겹치는 것도 넘긴다.
    tidy면 이동이 가장 짧은 순서로 바꾼다 (AI 코스는 파이프라인이 이미 했고, 카드 글도 그 순서로 썼다)."""
    food = {c.place_id for c in tools.candidates.candidates if FOOD in c.categories}
    for plan in plans:
        if len(picked) >= limit:
            return
        key = _plan_key(plan)
        if plan.region != tools.region or key in seen:
            continue
        if apart_from is not None and _too_alike(plan, [*apart_from, *(p for p, _ in picked)], food):
            continue
        check = tools.validate_plan(plan)
        if tidy:
            from app.agent.route_order import choose_order  # agent가 이 모듈을 가져다 써서 여기서 부른다

            best = choose_order(plan, check, tools.data.places, tools.validate_plan)
            plan, check = best.plan, best.check
        if check.passed:
            picked.append((plan, check))
            seen.add(key)


def _dump(items) -> list:
    return [json.loads(x.model_dump_json()) for x in items]


@dataclass
class _Attempt:
    """지역 묶음 하나를 한 지역에서 해 본 결과."""

    region: str
    tools: CourseTools | None = None
    picked: list = field(default_factory=list)
    fallback: bool = False
    attempts: int = 1
    glog: Any = None
    ok: bool = False
    timed_out: bool = False
    short: str = ""
    sample: bool = False  # 예시 코스가 들어갔다 (응답 fallback). 규칙 조합기 코스는 조건에 맞춘 것이라 아니다


def _for_ai(request: GenerateRequest, tools: CourseTools) -> tuple[GenerateRequest, CourseTools]:
    """AI에 줄 조건. 출발·귀가 시각을 실제로 타게 될 차에 맞춘다 (12/22 시각표를 넣은 뒤).

    고른 시각만 주면 AI가 버스를 기다리는 시간을 몰라 긴 코스를 내고, 고치다가 시간 제한을 넘긴다.
    검증(tools.data)과 후보 목록은 사용자가 고른 시각 그대로다."""
    data = tools.data
    if _round_trip_from_hub(request):
        start, end = ride_window(request.depart_after, request.return_by, data.outbound, data.inbound)
        change = {"depart_after": start, "return_by": end}
    else:
        # AI에는 코스 지역으로 가는 차를 타는 지역만 알린다 (갈아타면 대전). 고른 위치의 좌표는 보내지 않는다
        start, end = _window(data)
        change = {"depart_after": start, "return_by": end, "start_point": None, "end_point": None,
                  "start_region": HUB if data.first else request.start_region}
    asked = request.model_copy(update=change)
    if asked == request:
        return request, tools
    return asked, replace(tools, request=asked)  # list_candidates가 같은 후보를 돌려주게


def _without_ai(deps: GenerateDeps, request: GenerateRequest, snap, regions: list[str],
                need: int, options: Options, used: list[PlanDraft] | None = None) -> _Attempt | None:
    """AI를 더 기다리지 않을 때: 예시 코스와 규칙 조합기로 채운다 (검증 통과한 것만). 못 채우면 None.
    used는 이미 다른 모자에 들어간 코스다 (같은 코스를 또 고르지 않는다)."""
    from app.services.stub_planner import stub_generate_courses

    for region in regions:
        out = _Attempt(region=region, fallback=True)
        fitted = _fitted(request, options.reach[region])
        skip = options.skip.get(region, frozenset())
        out.tools = without(build_tools(snap, fitted, region=region, travel=deps.travel), skip)
        got: set = {_plan_key(p) for p in used or []}
        ready = _examples(deps, region, skip)
        _pick(out.tools, ready, out.picked, got, limit=need, apart_from=used or [], tidy=True)
        if len(out.picked) < need:
            made = options.ready.get(region) or stub_generate_courses(fitted, out.tools).plans
            _pick(out.tools, made, out.picked, got, limit=need, apart_from=used or [], tidy=True)
            # 겹치는 것밖에 없으면 그것이라도
            _pick(out.tools, [*ready, *made], out.picked, got, limit=need, tidy=True)
        if len(out.picked) == need:
            samples = {_plan_key(p) for p in ready}
            out.sample = any(_plan_key(p) in samples for p, _ in out.picked)
            return out
    return None


def _examples(deps: GenerateDeps, region: str, skip: frozenset[str] = frozenset()) -> list[PlanDraft]:
    """skip(다시 뽑기에서 뺀 장소)이 들어간 예시는 뺀다."""
    return [
        PlanDraft(region=ex.region, title=ex.title,
                  stops=[PlanStop(place_id=s["place_id"], stay_min=s["stay_min"]) for s in ex.stops])
        for ex in deps.examples.ready(region)
        if skip.isdisjoint(s["place_id"] for s in ex.stops)
    ]


def _try_region(deps: GenerateDeps, request: GenerateRequest, snap, region: str, need: int,
                wait: float, deadline: float, max_retries: int,
                found: list[PlanDraft] | None = None, skip: frozenset[str] = frozenset()) -> _Attempt:
    """한 지역에서 need개를 채워 본다: 파이프라인 → 서버 재검증 → 모자라면 예시 코스.
    found: 그 지역에서 찾아 둔 코스. AI 코스가 떨어지면 파이프라인이 대신 쓴다.
    skip: 다시 뽑기에서 이미 보여 줘서 AI 후보에서 뺄 장소."""
    out = _Attempt(region=region)
    tools = without(build_tools(snap, request, region=region, travel=deps.travel), skip)
    out.tools = tools
    try:
        result, out.glog = _run_pipeline(deps, *_for_ai(request, tools), wait, deadline, need, found)
    except FutureTimeout:
        out.timed_out = True
        return out
    out.attempts = min(max(result.attempts, 1), max_retries)
    # AI가 고른 코스가 아닌 것이 들어갔는지는 generations.fallback에 남긴다
    out.fallback = any(t.get("kind") == "ready" and t.get("passed")
                       for t in getattr(out.glog, "trace", None) or [])
    got: set = set()  # 지역이 다르면 장소도 달라서 묶음끼리 겹칠 일은 없다
    _pick(tools, result.plans, out.picked, got, limit=need)
    if len(out.picked) < need:
        before = len(out.picked)
        ready = _examples(deps, tools.region, skip)
        _pick(tools, ready, out.picked, got, limit=need, apart_from=[], tidy=True)
        _pick(tools, ready, out.picked, got, limit=need, tidy=True)  # 겹치는 것밖에 없으면 그것이라도
        out.sample = len(out.picked) == need and len(out.picked) > before
        out.fallback = out.fallback or out.sample
    out.ok = len(out.picked) == need
    out.short = f"{tools.region} 통과 {len(out.picked)}/{need}개 (파이프라인 ok={result.ok})"
    return out


def generate(request: GenerateRequest, deps: GenerateDeps) -> dict:
    t0 = time.monotonic()
    rules = config.rules()
    timeout = deps.timeout_sec if deps.timeout_sec is not None else rules["generate_timeout_sec"]
    ai_wait = min(timeout, rules["ai_wait_sec"])
    _check_request(request)
    row: dict = {"request": _record_request(request), "seed": request.seed,
                 "model": os.getenv("LLM_MODEL") if deps.pipeline_name == "agent" else deps.pipeline_name}

    def fail(code: str, detail: str, **fmt) -> ApiError:
        # generations.attempts·fallback은 not null이라, 실패 기록에도 값을 넣는다 (빠지면 기록이 남지 않았다)
        row.setdefault("attempts", 1)
        row.setdefault("fallback", False)
        row.update(error_code=code, duration_ms=int((time.monotonic() - t0) * 1000))
        try:
            deps.store.save(row)
        except Exception:
            log.exception("generations 기록 실패")
        return ApiError(code, detail, **fmt)

    try:
        snap = current_snapshot(deps.conn)  # 한 번 읽은 것을 지역마다 나눠 쓴다
        regions = region_order(snap, request.seed, rules)
    except NoRegionAvailable as e:
        raise fail("NO_COURSE", str(e)) from e
    shown = read_shown(deps.store.load, str(request.redraw_of) if request.redraw_of else None)
    options = _reachable(deps, request, snap, regions, shown)
    reach = options.reach
    regions = list(reach)
    if not regions:
        way = f"{request.start_region} → {request.end_region}"
        raise fail("NO_COURSE", f"{way}: 다녀올 수 있는 지역이 없다")
    pattern, slots = card_regions(regions, request.seed, CARD_COUNT)
    log.info("모자 지역: %s %s", pattern, slots)

    # 같은 지역끼리 묶고, 묶음들을 동시에 부른다 (지역마다 차례로 부르면 60초를 넘길 수 있다).
    # 한 지역에서 필요한 수를 못 채운 묶음은 아직 안 쓴 다음 지역으로 통째로 바꿔 다음 차례에
    # 다시 해 본다 (모자 지역 경우가 유지된다). 다음 지역은 묶음 순서대로 나눠 줘서 seed가 같으면 같다.
    want = {r: slots.count(r) for r in dict.fromkeys(slots)}
    spare = [r for r in regions if r not in want]
    current = {g: g for g in want}  # 묶음 원래 지역 → 지금 해 볼 지역
    done: dict[str, tuple[list, CourseTools]] = {}  # 묶음 원래 지역 → (통과 코스, tools)
    # 시간이 빠듯한 지역은 되는 코스가 몇 개 없어 AI가 거의 못 찾는다. 기다리지 않고 찾아 둔 코스를 쓴다
    pending = [g for g in want if not reach[g].tight]
    sample = False
    attempts, fallback, short, timed_out = 1, False, "", False
    while pending:
        spent = time.monotonic() - t0
        if spent >= ai_wait:
            timed_out = True
            break
        pool = ThreadPoolExecutor(max_workers=len(pending))
        try:
            futs = {g: pool.submit(_try_region, deps, _fitted(request, reach[current[g]]), snap, current[g],
                                   want[g], ai_wait - spent, timeout - spent, rules["max_retries"],
                                   options.ready.get(current[g]),
                                   options.skip.get(current[g], frozenset()))
                    for g in pending}
            outs = {g: futs[g].result() for g in pending}
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        retry, failed = [], False
        for g in pending:  # 기록은 묶음 순서대로 (스레드가 끝난 순서와 상관없이 같게)
            o = outs[g]
            if o.tools is not None:
                row.setdefault("candidates", []).extend(c.place_id for c in o.tools.candidates.candidates)
            _record_log(row, o.glog)
            if o.timed_out:
                timed_out = failed = True
                continue
            attempts = max(attempts, o.attempts)
            if o.ok:
                done[g] = (o.picked, o.tools)
                fallback, sample = fallback or o.fallback, sample or o.sample
                continue
            short = o.short
            if ai_wait - (time.monotonic() - t0) < ai_wait / 2:  # 다른 지역을 AI로 처음부터 하기엔 늦었다
                timed_out = failed = True
            elif spare:
                current[g] = spare.pop(0)
                retry.append(g)
            else:
                failed = True
        if failed:  # AI로 더 해 볼 지역이 없다. 못 채운 모자는 아래에서 준비된 코스로 채운다
            break
        pending = retry
    # AI가 못 채운 모자는 까닭과 상관없이 준비된 코스로 채운다 (오류 화면은 되는 코스가 정말 없을 때만)
    for g in want:
        if g in done:
            continue
        used = [p for picked, _ in done.values() for p, _ in picked]
        # 그 지역도 남은 지역도 안 되면 이미 채운 지역에서 다른 코스를 고른다 (지역은 겹친다)
        again = list(dict.fromkeys(t.region for _, t in done.values()))
        o = _without_ai(deps, request, snap, [current[g], *spare, *again], want[g], options, used)
        if o is None:
            break
        if o.region in spare:
            spare.remove(o.region)
        done[g] = (o.picked, o.tools)
        fallback, sample = True, sample or o.sample
        why = "시간이 빠듯한 지역이라" if reach[o.region].tight else (
            f"{ai_wait}s 안에 AI 코스를 못 받아" if timed_out else "AI가 코스를 못 채워")
        log.warning("%s: %s 준비된 코스로 채움", o.region, why)
    row["region"] = ",".join(dict.fromkeys(t.region for _, t in done.values())) or regions[0]
    # AI가 늦었어도 여기까지 왔으면 준비된 코스도 다 찾아본 뒤다. 다시 눌러도 같으니
    # 시간 초과가 아니라 조건을 바꾸라고 안내한다
    if len(done) < len(want):
        plans = [p for picked, _ in done.values() for p, _ in picked]
        checks = [c for picked, _ in done.values() for _, c in picked]
        row.update(plans=_dump(plans), checks=_dump(checks), attempts=attempts, fallback=fallback)
        raise fail("NO_COURSE", short or f"시간 초과 {timeout}s (timed_out={timed_out})")

    # 모자 순서(slots)대로 카드를 놓는다. 묶음이 다른 지역으로 바뀌었으면 바뀐 지역으로
    queues = {g: list(picked) for g, (picked, _) in done.items()}
    ordered = [(*queues[g].pop(0), done[g][1]) for g in slots]
    places = {p.id: p for p in snap.places(verified_only=False)}
    cards = [serialize_card(i, plan, check, request.reveal_mode, places, t.data.outbound, t.data.inbound,
                            request.lang, first=t.data.first, last=t.data.last,
                            risk_flags=reach[t.region].risk_flags,
                            party=request.male_count + request.female_count)
             for i, (plan, check, t) in enumerate(ordered)]
    row.update(plans=_dump(p for p, _, _ in ordered), checks=_dump(c for _, c, _ in ordered),
               attempts=attempts, fallback=fallback, duration_ms=int((time.monotonic() - t0) * 1000))
    gid = deps.store.save(row)
    _prepare(deps, gid, request, [p for p, _, _ in ordered], places)
    return {"generation_id": gid, "reveal_mode": request.reveal_mode, "cards": cards,
            "attempts": attempts, "fallback": sample}
