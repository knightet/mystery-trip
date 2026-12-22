"""POST /courses/generate 흐름 (B7).

build_tools → 파이프라인 run_generation(request, tools, deadline_sec=남은 시간) (generate_timeout_sec 안에)
→ 통과한 코스를 서버가 한 번 더 검증
→ 모자라면 예시 코스(fallback_ready) 중 그날 통과하는 것으로 채움 (fallback=true)
모자 3개의 지역은 card_regions가 정한다 (모두 같음 / 2개 같고 1개 다름 / 모두 다름, 12/22 기본안 변경).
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
from typing import Any, Protocol

from agent_io import GenerateRequest, PlanDraft, PlanResult, PlanStop

from app import config
from app.candidates import NoRegionAvailable, card_regions, region_order
from app.clock import KST
from app.errors import ApiError
from app.repo.examples import ExampleRepo
from app.services.cards import serialize_card
from app.services.tools import CourseTools, _as_repo, build_tools, snapshot
from app.timetable import ride_window
from app.validator.engine import TravelFn

log = logging.getLogger(__name__)

Pipeline = Callable[[GenerateRequest, CourseTools], PlanResult]
CARD_COUNT = 3  # 계약 GenerateResponse.cards minItems = maxItems = 3


# ---------------------------------------------------------------- generations 기록
class GenerationStore(Protocol):
    def save(self, row: dict) -> str: ...


@dataclass
class MemoryGenerationStore:
    rows: dict[str, dict] = field(default_factory=dict)

    def save(self, row: dict) -> str:
        gid = str(uuid.uuid4())
        self.rows[gid] = row
        return gid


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
                   need: int = CARD_COUNT):
    """AI 파이프라인이면 같은 모듈의 run_generation(로그·시간 제한 포함)을 부르고, 아니면 그대로 부른다.

    run_generation은 GenerationRun(result, log)을 돌려준다. 남은 시간을 deadline_sec로 넘겨
    파이프라인이 시간 안에 끝날 라운드만 돌게 한다. run_generation이 plan_count를 받으면
    그 지역에 필요한 코스 수(need)를 넘긴다 (A '필요한 개수만 만들기').
    """
    if deps.pipeline_name == "agent":
        module = sys.modules.get(getattr(deps.pipeline, "__module__", "") or "")
        run = getattr(module, "run_generation", None)
        if run is not None:
            extra = {"plan_count": need} if _accepts(run, "plan_count") else {}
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


def _check_request(request: GenerateRequest) -> None:
    start, end = request.depart_after.astimezone(KST), request.return_by.astimezone(KST)
    if end <= start:
        raise ApiError("VALIDATION_ERROR", "return_by <= depart_after")
    if start.date() != request.trip_date:
        raise ApiError("VALIDATION_ERROR", "depart_after 날짜가 trip_date와 다름")


def _run_pipeline(deps: GenerateDeps, request: GenerateRequest, tools: CourseTools,
                  timeout: float, need: int = CARD_COUNT) -> tuple[PlanResult, Any]:
    """(PlanResult, 파이프라인 기록 또는 None). 시간 제한은 파이프라인에도 넘기고 여기서도 막는다."""
    remaining = max(timeout, 0.001)
    pool = ThreadPoolExecutor(max_workers=1)
    fut = pool.submit(_call_pipeline, deps, request, tools, remaining, need)
    try:
        out = fut.result(timeout=remaining)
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


def _pick(tools: CourseTools, plans: list[PlanDraft], picked: list, seen: set,
          limit: int = CARD_COUNT) -> None:
    """서버가 한 번 더 검증해 통과한 것만, 같은 장소 묶음은 한 번만 (limit개까지)."""
    for plan in plans:
        if len(picked) >= limit:
            return
        key = frozenset(s.place_id for s in plan.stops)
        if plan.region != tools.region or key in seen:
            continue
        check = tools.validate_plan(plan)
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
    ai_down: bool = False  # AI가 답하지 않았거나 시간이 모자라 멈췄다 (조건이 빡빡한 것과 구분)
    short: str = ""


def _for_ai(request: GenerateRequest, tools: CourseTools) -> tuple[GenerateRequest, CourseTools]:
    """AI에 줄 조건. 출발·귀가 시각을 실제로 타게 될 차에 맞춘다 (12/22 시각표를 넣은 뒤).

    고른 시각만 주면 AI가 버스를 기다리는 시간을 몰라 긴 코스를 내고, 고치다가 시간 제한을 넘긴다.
    검증(tools.data)과 후보 목록은 사용자가 고른 시각 그대로다."""
    start, end = ride_window(request.depart_after, request.return_by, tools.data.outbound, tools.data.inbound)
    if (start, end) == (request.depart_after, request.return_by):
        return request, tools
    asked = request.model_copy(update={"depart_after": start, "return_by": end})
    return asked, replace(tools, request=asked)  # list_candidates가 같은 후보를 돌려주게


def _without_ai(deps: GenerateDeps, request: GenerateRequest, snap, regions: list[str],
                need: int) -> _Attempt | None:
    """시간이 다 됐을 때: 예시 코스와 임시 조합기로 채운다 (검증 통과한 것만). 못 채우면 None."""
    from app.services.stub_planner import stub_generate_courses

    for region in regions:
        out = _Attempt(region=region, fallback=True)
        out.tools = build_tools(snap, request, region=region, travel=deps.travel)
        got: set = set()
        _pick(out.tools, _examples(deps, region), out.picked, got, limit=need)
        if len(out.picked) < need:
            _pick(out.tools, stub_generate_courses(request, out.tools).plans, out.picked, got, limit=need)
        if len(out.picked) == need:
            return out
    return None


def _examples(deps: GenerateDeps, region: str) -> list[PlanDraft]:
    return [
        PlanDraft(region=ex.region, title=ex.title,
                  stops=[PlanStop(place_id=s["place_id"], stay_min=s["stay_min"]) for s in ex.stops])
        for ex in deps.examples.ready(region)
    ]


def _try_region(deps: GenerateDeps, request: GenerateRequest, snap, region: str, need: int,
                left: float, max_retries: int) -> _Attempt:
    """한 지역에서 need개를 채워 본다: 파이프라인 → 서버 재검증 → 모자라면 예시 코스."""
    out = _Attempt(region=region)
    tools = build_tools(snap, request, region=region, travel=deps.travel)
    out.tools = tools
    try:
        result, out.glog = _run_pipeline(deps, *_for_ai(request, tools), left, need)
    except FutureTimeout:
        out.timed_out = True
        return out
    out.attempts = min(max(result.attempts, 1), max_retries)
    out.ai_down = getattr(out.glog, "reason", None) in ("LLM_UNAVAILABLE", "TIMEOUT")
    got: set = set()  # 지역이 다르면 장소도 달라서 묶음끼리 겹칠 일은 없다
    _pick(tools, result.plans, out.picked, got, limit=need)
    if len(out.picked) < need:
        before = len(out.picked)
        _pick(tools, _examples(deps, tools.region), out.picked, got, limit=need)
        out.fallback = len(out.picked) == need and len(out.picked) > before
    out.ok = len(out.picked) == need
    out.short = f"{tools.region} 통과 {len(out.picked)}/{need}개 (파이프라인 ok={result.ok})"
    return out


def generate(request: GenerateRequest, deps: GenerateDeps) -> dict:
    t0 = time.monotonic()
    rules = config.rules()
    timeout = deps.timeout_sec if deps.timeout_sec is not None else rules["generate_timeout_sec"]
    _check_request(request)
    row: dict = {"request": json.loads(request.model_dump_json()), "seed": request.seed,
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
        snap = snapshot(_as_repo(deps.conn))  # DB는 한 번만 읽고 지역마다 나눠 쓴다
        regions = region_order(snap, request.seed, rules)
    except NoRegionAvailable as e:
        raise fail("NO_COURSE", str(e)) from e
    pattern, slots = card_regions(regions, request.seed, CARD_COUNT)
    log.info("모자 지역: %s %s", pattern, slots)

    # 같은 지역끼리 묶고, 묶음들을 동시에 부른다 (지역마다 차례로 부르면 60초를 넘길 수 있다).
    # 한 지역에서 필요한 수를 못 채운 묶음은 아직 안 쓴 다음 지역으로 통째로 바꿔 다음 차례에
    # 다시 해 본다 (모자 지역 경우가 유지된다). 다음 지역은 묶음 순서대로 나눠 줘서 seed가 같으면 같다.
    want = {r: slots.count(r) for r in dict.fromkeys(slots)}
    spare = [r for r in regions if r not in want]
    current = {g: g for g in want}  # 묶음 원래 지역 → 지금 해 볼 지역
    done: dict[str, tuple[list, CourseTools]] = {}  # 묶음 원래 지역 → (통과 코스, tools)
    pending = list(want)
    attempts, fallback, short, timed_out, ai_down = 1, False, "", False, False
    while pending:
        left = timeout - (time.monotonic() - t0)
        if left <= 0:
            timed_out = True
            break
        pool = ThreadPoolExecutor(max_workers=len(pending))
        try:
            futs = {g: pool.submit(_try_region, deps, request, snap, current[g], want[g], left,
                                   rules["max_retries"]) for g in pending}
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
                fallback = fallback or o.fallback
                continue
            short = o.short
            if spare:
                current[g] = spare.pop(0)
                retry.append(g)
            else:
                failed = True
                ai_down = ai_down or o.ai_down
        if failed:  # 한 묶음이라도 끝내 못 채우면 응답은 NO_COURSE라 더 해 볼 필요가 없다
            break
        pending = retry
    if timed_out or ai_down:  # 오류 화면 대신 준비된 코스를 준다
        for g in want:
            if g in done:
                continue
            o = _without_ai(deps, request, snap, [current[g], *spare], want[g])
            if o is None:
                break
            if o.region in spare:
                spare.remove(o.region)
            done[g] = (o.picked, o.tools)
            fallback = True
            log.warning("%s: %s 준비된 코스로 채움", o.region,
                        f"시간 제한 {timeout}s 안에 AI 코스를 못 받아" if timed_out else "AI가 답하지 않아")
    row["region"] = ",".join(dict.fromkeys(t.region for _, t in done.values())) or regions[0]
    if timed_out and not done:
        row.update(attempts=attempts, fallback=fallback)
        raise fail("GENERATION_TIMEOUT", f"{timeout}s", sec=int(timeout))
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
                            request.lang)
             for i, (plan, check, t) in enumerate(ordered)]
    row.update(plans=_dump(p for p, _, _ in ordered), checks=_dump(c for _, c, _ in ordered),
               attempts=attempts, fallback=fallback, duration_ms=int((time.monotonic() - t0) * 1000))
    gid = deps.store.save(row)
    return {"generation_id": gid, "reveal_mode": request.reveal_mode, "cards": cards,
            "attempts": attempts, "fallback": fallback}
