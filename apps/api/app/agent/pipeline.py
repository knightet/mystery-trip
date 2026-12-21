"""코스 만들기 흐름 (A2): 후보 → LLM 조합 → 검증 → 실패 이유를 붙여 재조합.

- 서버(B7)는 generate_courses(request, tools) -> PlanResult를 부른다. 예시 코스 대체는 서버만 한다.
- generations 기록용 칸(conditions·candidates·model·prompt_version·seed·reason 등)은 PlanResult에 없어서
  run_generation()이 PlanResult와 GenerationLog를 같이 돌려준다 (agent_io는 바꾸지 않았다).
- 시간·돈·막차 계산은 하지 않는다. tools.validate_plan만 믿는다. get_travel은 부르지 않는다
  (이동 시간은 validator가 안에서 구한다. 여기서 부르면 시간 계산을 따로 하게 된다).
- 횟수 세기
    라운드(attempts): compose_plans 호출 1번 + 성공했다면 각 안 검증. 형식 오류로 답을 못 받은 라운드도
      1라운드로 센다(무한 루프 방지). 최대 rules.json max_retries.
    형식 재요청: compose_plans 안에서 라운드마다 최대 max_retries (llm_calls에 합산).
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any

from agent_io import (
    AgentTools,
    Candidate,
    GenerateRequest,
    PlanDraft,
    PlanResult,
    ValidationFailure,
    ValidationResult,
)

from app.agent.diversity import (
    load_seed_examples,
    match_theme,
    pick_example,
    plan_themes,
    render_example,
    render_themes,
    resolve_seed,
    shuffle_candidates,
)
from app.agent.llm import LLMClient
from app.agent.planner import compose_plans
from app.agent.prompt import PLAN_COUNT, PROMPT_VERSION, intensity_info
from app.clock import KST
from app.config import rules
from app.repo.examples import ExampleCourse

log = logging.getLogger(__name__)

# GenerationLog.reason 코드
POOL_TOO_SMALL = "POOL_TOO_SMALL"
NO_PASS = "NO_PASS"
LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
TIMEOUT = "TIMEOUT"

_FIX_TEXT = {
    "REPLACE_PLACE": "그 장소를 다른 후보로 바꾼다",
    "DROP_PLACE": "그 장소를 빼고 다른 후보를 넣는다",
    "REORDER": "순서를 바꾼다(마감이 있는 장소를 앞으로)",
    "SHORTEN_STAY": "머무는 시간을 줄인다",
    "START_EARLIER": "더 일찍 시작하는 구성으로 바꾼다",
}


@dataclass
class GenerationLog:
    """generations 테이블에 남길 값 (저장은 서버 API가 한다)."""

    conditions: dict[str, Any]
    candidates: list[str]  # place_id. LLM에 보낸 순서(seed로 섞은 뒤)
    plans: list[PlanDraft]
    checks: list[ValidationResult]
    attempts: int  # 검증 라운드 수
    llm_calls: int  # 형식 재요청을 포함한 LLM 호출 수
    model: str | None  # LLM_MODEL 환경변수 값 (코드에는 모델 이름을 쓰지 않는다)
    prompt_version: str
    seed: int  # 요청 seed. 요청에 없으면 새로 정한 값 (다시 돌리면 같은 후보 순서)
    reason: str | None = None  # 3장을 못 채운 이유 코드
    reason_ko: str | None = None
    unresolved: list[str] = field(default_factory=list)  # 채우지 못한 프롬프트 자리


@dataclass
class GenerationRun:
    result: PlanResult
    log: GenerationLog


def _conditions(request: GenerateRequest, region: str | None, place_count: int) -> dict[str, Any]:
    start = request.depart_after.astimezone(KST)
    return {
        "trip_date": request.trip_date.isoformat(),
        "weekday": "월화수목금토일"[request.trip_date.weekday()],
        "depart_after": start.isoformat(),
        "return_by": request.return_by.astimezone(KST).isoformat(),
        "budget_per_person": request.budget_per_person,
        "male_count": request.male_count,
        "female_count": request.female_count,
        "intensity": request.intensity,
        "place_count": place_count,
        "reveal_mode": request.reveal_mode,
        "region": region,
    }


def overlap_ratio(a: PlanDraft, b: PlanDraft) -> float:
    ids_a = {s.place_id for s in a.stops}
    ids_b = {s.place_id for s in b.stops}
    return len(ids_a & ids_b) / max(1, min(len(ids_a), len(ids_b)))


def _too_similar(plan: PlanDraft, kept: list[PlanDraft], max_ratio: float) -> PlanDraft | None:
    for other in kept:
        if overlap_ratio(plan, other) > max_ratio:
            return other
    return None


def _failure_line(title: str, f: ValidationFailure) -> str:
    where = f" (place_id {f.place_id})" if f.place_id else ""
    return f"- \"{title}\": [{f.rule}] {f.message_ko}{where} → {_FIX_TEXT.get(f.fix_hint, f.fix_hint)}"


def _build_notes(need: int, kept: list[PlanDraft], problems: list[str]) -> str:
    lines = [f"[이전 라운드 결과 — 부족한 {need}개 코스만 새로 만들어 JSON으로만 답하라]"]
    if kept:
        lines.append("이미 통과한 코스(이 코스들과 장소가 겹치지 않게 만든다):")
        for p in kept:
            lines.append(f"- \"{p.title}\": " + ", ".join(s.place_id for s in p.stops))
    if problems:
        lines.append("통과하지 못한 이유 (고칠 방법을 따른다):")
        lines.extend(problems)
    return "\n".join(lines)


def run_generation(
    request: GenerateRequest,
    tools: AgentTools,
    *,
    client: LLMClient | None = None,
    deadline_sec: float | None = None,
    examples: list[ExampleCourse] | None = None,
    exclude_example_codes: frozenset[str] = frozenset(),
) -> GenerationRun:
    """examples: 서버가 읽어 준 예시 코스(place_id 기준).
    None이면 db/seed/example_courses.json을 이름으로 맞춘다.
    exclude_example_codes: eval 홀드아웃에 든 예시 코스 code (few-shot에 쓰지 않는다).
    """
    cfg = rules()
    max_rounds = int(cfg["max_retries"])
    max_overlap = float(cfg["max_overlap_ratio"])
    limit = deadline_sec if deadline_sec is not None else float(cfg["generate_timeout_sec"])
    started = time.monotonic()
    deadline = started + limit
    longest_round = 0.0  # 지금까지 가장 오래 걸린 라운드(초). 새 라운드가 마감 안에 끝날 여유가 있는지 본다
    _, place_count = intensity_info(request.intensity)

    seed = resolve_seed(request.seed)
    candidates: list[Candidate] = shuffle_candidates(tools.list_candidates(request), seed)
    region = candidates[0].region if candidates else None
    state = {"llm_calls": 0, "unresolved": []}

    def finish(
        kept: list[tuple[PlanDraft, ValidationResult]],
        failures: list[ValidationResult],
        rounds: int,
        reason: tuple[str, str] | None,
    ) -> GenerationRun:
        ok = len(kept) == PLAN_COUNT
        if ok:
            reason = None
        plans = [p for p, _ in kept]
        checks = [c for _, c in kept]
        result = PlanResult(
            ok=ok, plans=plans, checks=checks, failures=[] if ok else failures, attempts=rounds
        )
        glog = GenerationLog(
            conditions=_conditions(request, region, place_count),
            candidates=[c.place_id for c in candidates],
            plans=plans,
            checks=checks,
            attempts=rounds,
            llm_calls=state["llm_calls"],
            model=os.getenv("LLM_MODEL") or None,
            prompt_version=PROMPT_VERSION,
            seed=seed,
            reason=reason[0] if reason else None,
            reason_ko=reason[1] if reason else None,
            unresolved=state["unresolved"],
        )
        return GenerationRun(result=result, log=glog)

    regions = {c.region for c in candidates}
    if len(candidates) < place_count or len(regions) != 1:
        msg = f"장소 풀이 작아서 코스를 만들 수 없다 (후보 {len(candidates)}곳, 코스당 {place_count}곳 필요)"
        if len(regions) > 1:
            msg = f"후보가 지역 {len(regions)}곳에 걸쳐 있다 (지역 1곳이어야 한다)"
        return finish([], [], 0, (POOL_TOO_SMALL, msg))

    kept: list[tuple[PlanDraft, ValidationResult]] = []
    failures: list[ValidationResult] = []
    problems: list[str] = []  # 다음 라운드 메모에 넣을 이유
    rounds = 0
    reason: tuple[str, str] | None = None
    themes = plan_themes(candidates, seed, PLAN_COUNT, place_count)
    taken_themes: set[int] = set()  # 통과한 코스가 맡은 분위기 번호 (코스의 실제 카테고리 구성으로 정한다)
    pool = examples if examples is not None else load_seed_examples(candidates)
    shot = render_example(
        pick_example(pool, candidates, seed, exclude_example_codes), candidates
    )

    while rounds < max_rounds and len(kept) < PLAN_COUNT:
        if rounds and deadline - time.monotonic() <= longest_round:
            reason = (TIMEOUT, "생성 제한 시간이 다 되어 더 다시 고르지 않았다")
            break
        rounds += 1
        round_start = time.monotonic()
        need = PLAN_COUNT - len(kept)
        notes = _build_notes(need, [p for p, _ in kept], problems) if rounds > 1 else None
        open_themes = [i for i in range(len(themes)) if i not in taken_themes]
        extra = {
            "plan_count": str(need),
            "seed": str(seed),
            "plan_themes": render_themes([themes[i] for i in open_themes]),
        }
        if shot:
            extra["few_shot_examples"] = shot
        composed = compose_plans(request, candidates, client=client, extra=extra, notes=notes)
        state["llm_calls"] += composed.attempts
        state["unresolved"] = composed.unresolved
        if not composed.ok:
            if composed.error_kind in ("config", "transport"):
                reason = (LLM_UNAVAILABLE, f"LLM을 쓸 수 없다: {composed.error}")
                break
            problems = [f"- 이전 답을 쓸 수 없었다: {composed.error}"]
            longest_round = max(longest_round, time.monotonic() - round_start)
            continue

        problems = []
        round_failures: list[ValidationResult] = []
        for plan in composed.plans:
            if len(kept) >= PLAN_COUNT:
                break
            try:
                check = tools.validate_plan(plan)
            except Exception as e:  # 도구 하나가 실패해도 다른 안은 계속 본다
                log.warning("validate_plan 오류 (%s): %s", plan.title, e)
                problems.append(f"- \"{plan.title}\": 검증하지 못했다({e}) → 다른 후보로 바꾼다")
                continue
            if not check.passed:
                round_failures.append(check)
                problems.extend(_failure_line(plan.title, f) for f in check.failures)
                continue
            twin = _too_similar(plan, [p for p, _ in kept], max_overlap)
            if twin is not None:
                problems.append(
                    f"- \"{plan.title}\": 통과했지만 \"{twin.title}\"와 장소가 너무 겹친다"
                    " → 다른 장소로 구성한다"
                )
                continue
            kept.append((plan, check))
            taken_themes.add(match_theme(plan, candidates, themes, set(open_themes)))
        if round_failures:  # 검증 실패가 없던 라운드(예: 형식 오류)는 앞 라운드의 이유를 지우지 않는다
            failures = round_failures
        longest_round = max(longest_round, time.monotonic() - round_start)

    if len(kept) < PLAN_COUNT and reason is None:
        reason = (
            NO_PASS,
            f"{rounds}번 다시 골랐지만 통과한 코스가 {len(kept)}개뿐이다 (장소 풀이 작거나 조건이 빡빡함)",
        )
    return finish(kept, failures, rounds, reason)


def generate_courses(
    request: GenerateRequest,
    tools: AgentTools,
    *,
    client: LLMClient | None = None,
    examples: list[ExampleCourse] | None = None,
    exclude_example_codes: frozenset[str] = frozenset(),
) -> PlanResult:
    """서버 B7이 부르는 진입점. 기록 칸(seed 포함)이 필요하면 run_generation()을 쓴다."""
    return run_generation(
        request, tools, client=client, examples=examples, exclude_example_codes=exclude_example_codes
    ).result
