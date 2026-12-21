"""POST /courses/generate 흐름 (B7).

build_tools → 파이프라인 run_generation(request, tools, deadline_sec=남은 시간) (generate_timeout_sec 안에)
→ 통과한 코스를 서버가 한 번 더 검증
→ 모자라면 예시 코스(fallback_ready) 중 그날 통과하는 것으로 채움 (fallback=true)
→ 그래도 3개가 안 되면 다음 지역으로 다시 (DEMO_REGION이 없을 때만, 시간 안에서)
→ serialize_card → generations 기록.
예시 코스 대체는 여기서만 한다 (파이프라인 A4는 하지 않는다, contract_draft 4-6).
AI 파이프라인(generate_courses)은 같은 모듈의 run_generation()으로 부른다.
남은 시간을 넘겨 파이프라인이 스스로 라운드를 멈추고,
돌려준 기록(GenerationLog)의 prompt_version·seed·model을 generations에 남긴다.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from typing import Any, Protocol

from agent_io import GenerateRequest, PlanDraft, PlanResult, PlanStop, ValidationResult

from app import config
from app.candidates import NoRegionAvailable, region_order
from app.clock import KST
from app.errors import ApiError
from app.repo.examples import ExampleRepo
from app.services.cards import serialize_card
from app.services.tools import CourseTools, _as_repo, build_tools, snapshot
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


def _call_pipeline(deps: GenerateDeps, request: GenerateRequest, tools: CourseTools, remaining: float):
    """AI 파이프라인이면 같은 모듈의 run_generation(로그·시간 제한 포함)을 부르고, 아니면 그대로 부른다.

    run_generation은 GenerationRun(result, log)을 돌려준다. 남은 시간을 deadline_sec로 넘겨
    파이프라인이 시간 안에 끝날 라운드만 돌게 한다.
    """
    if deps.pipeline_name == "agent":
        module = sys.modules.get(getattr(deps.pipeline, "__module__", "") or "")
        run = getattr(module, "run_generation", None)
        if run is not None:
            return run(request, tools, deadline_sec=remaining)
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
                  timeout: float) -> tuple[PlanResult, Any]:
    """(PlanResult, 파이프라인 기록 또는 None). 시간 제한은 파이프라인에도 넘기고 여기서도 막는다."""
    remaining = max(timeout, 0.001)
    pool = ThreadPoolExecutor(max_workers=1)
    fut = pool.submit(_call_pipeline, deps, request, tools, remaining)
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


def _pick(tools: CourseTools, plans: list[PlanDraft], picked: list, seen: set) -> None:
    """서버가 한 번 더 검증해 통과한 것만, 같은 장소 묶음은 한 번만."""
    for plan in plans:
        if len(picked) >= CARD_COUNT:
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

    # 첫 지역에서 3개가 안 나오면 다음 지역을 이어서 해 본다 (작은 지역은 '빡세게'에서 자주 모자란다)
    for i, region in enumerate(regions):
        tools = build_tools(snap, request, region=region, travel=deps.travel)
        row.update(region=tools.region, candidates=[c.place_id for c in tools.candidates.candidates])
        try:
            result, glog = _run_pipeline(deps, request, tools, timeout - (time.monotonic() - t0))
        except FutureTimeout as e:
            if i == 0:
                raise fail("GENERATION_TIMEOUT", f"{timeout}s", sec=int(timeout)) from e
            break  # 다음 지역을 해 보다 시간이 다 됐다 → 아래에서 NO_COURSE

        picked: list[tuple[PlanDraft, ValidationResult]] = []
        seen: set = set()
        _record_log(row, glog)
        _pick(tools, result.plans, picked, seen)
        fallback = False
        if len(picked) < CARD_COUNT:
            before = len(picked)
            examples = [
                PlanDraft(region=ex.region, title=ex.title,
                          stops=[PlanStop(place_id=s["place_id"], stay_min=s["stay_min"]) for s in ex.stops])
                for ex in deps.examples.ready(tools.region)
            ]
            _pick(tools, examples, picked, seen)
            fallback = len(picked) > before
        if len(picked) >= CARD_COUNT or time.monotonic() - t0 >= timeout:
            break
    if len(picked) < CARD_COUNT:
        row.update(plans=_dump(p for p, _ in picked), checks=_dump(c for _, c in picked),
                   attempts=min(max(result.attempts, 1), rules["max_retries"]), fallback=fallback)
        raise fail("NO_COURSE", f"{tools.region} 통과 {len(picked)}개 (파이프라인 ok={result.ok})")

    places = {p.id: p for p in tools.repo.places(verified_only=False)}
    out, inb = tools.data.outbound, tools.data.inbound
    cards = [serialize_card(i, plan, check, request.reveal_mode, places, out, inb)
             for i, (plan, check) in enumerate(picked)]
    attempts = min(max(result.attempts, 1), rules["max_retries"])
    row.update(plans=_dump(p for p, _ in picked), checks=_dump(c for _, c in picked), attempts=attempts,
               fallback=fallback, duration_ms=int((time.monotonic() - t0) * 1000))
    gid = deps.store.save(row)
    return {"generation_id": gid, "reveal_mode": request.reveal_mode, "cards": cards,
            "attempts": attempts, "fallback": fallback}
