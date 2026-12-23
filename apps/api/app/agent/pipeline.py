"""코스 만들기 흐름 (A2) + 실패한 코스만 다시 고르기 (A4): 후보 → LLM 조합 → 검증 → 실패 이유로 재조합.

- 1라운드는 compose_plans로 필요한 수(plan_count, 기본 3)만큼 받는다. 그 뒤 라운드는 통과 못 한 안마다
  replan_plan(course_replan.v1)으로 그 코스만 고친다. 통과한 코스(kept)는 다시 고르지 않는다.
  아직 한 안도 못 받은 자리만 compose_plans로 새로 받는다.

- 서버(B7)는 generate_courses(request, tools) -> PlanResult를 부른다. 예시 코스 대체는 서버만 한다.
- generations 기록용 칸(conditions·candidates·model·prompt_version·seed·reason 등)은 PlanResult에 없어서
  run_generation()이 PlanResult와 GenerationLog를 같이 돌려준다 (agent_io는 바꾸지 않았다).
- 시간·돈·막차 계산은 하지 않는다. tools.validate_plan만 믿는다. get_travel은 부르지 않는다
  (이동 시간은 validator가 안에서 구한다. 여기서 부르면 시간 계산을 따로 하게 된다).
- 횟수 세기
    라운드(attempts): 첫 시도를 포함한 총 라운드 수 (README #40).
      라운드 하나 = 다시 고르기·새 조합 호출들 + 각 안 검증.
      형식 오류로 답을 못 받은 라운드도 1라운드로 센다(무한 루프 방지). 최대 rules.json max_retries.
    형식 재요청: compose_plans·replan_plan 안에서 호출마다 최대 max_retries (llm_calls에 합산).
      라운드 수와는 따로 센다. 네트워크 재시도(llm_transport_retries)는 llm.complete_json이 따로 한다.
- 코스를 3개 만들 때, 맛집·카페가 아닌 같은 장소가 세 코스에 모두 들어가면 셋째 코스를 다시 고른다.
  그 코스는 검증을 통과한 것이라 처음 것 하나를 예비로 두고, 끝까지 셋째를 못 받으면 예비를 넣는다.
  trace의 spare 칸: held(걸려서 다시 고름) / used(예비로 최종에 들어감).
- 검증 때 장소·머무는 시간은 두고 방문 순서만 바꿔 본다 (route_order). 바꿨으면 trace 항목에 reorder
  (바꾸기 전후 순서와 이동 시간(분))를 남긴다. 바꾸지 않았으면 그 칸이 없다.
- 떨어진 안은 AI에 다시 묻기 전에 코드로 조금만 고쳐 본다 (repair: 머무는 시간 줄이기 → 장소 한두 곳 바꾸기).
  통과하면 같은 라운드에서 끝나고 trace에 kind "repair"로 남는다. 안 되면 전처럼 다음 라운드에 AI가 고친다.
- 서버가 그 지역에서 미리 찾아 둔 코스(ready)를 주면, 고쳐도 안 되는 안은 AI에 다시 묻지 않고 그 코스로 바꾼다
  (trace kind "ready"). 카드 글은 다른 코스와 똑같이 AI가 쓴다. ready가 없으면 전과 같다.
- 시도마다 "AI 초안 → 실패 이유 → 다시 고른 코스"를 GenerationLog.trace와 logging에 남긴다 (render_trace).
  키·사용자 위치는 남기지 않는다.
"""

from __future__ import annotations

import json
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

from agent_io import (
    AgentTools,
    Candidate,
    GenerateRequest,
    PlanDraft,
    PlanResult,
    ValidationResult,
)

from app.agent.card_text import COPY_PROMPT_VERSION, apply_titles, make_card_copies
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
from app.agent.planner import compose_plans, food_category
from app.agent.prompt import PLAN_COUNT, intensity_info, prompt_set
from app.agent.repair import repair_plan
from app.agent.replan import REPLAN_PROMPT_VERSION, ReplanResult, replan_plan
from app.agent.route_order import choose_order
from app.clock import KST
from app.config import rules
from app.repo.examples import ExampleCourse

log = logging.getLogger(__name__)

# GenerationLog.reason 코드
POOL_TOO_SMALL = "POOL_TOO_SMALL"
NO_PASS = "NO_PASS"
LLM_UNAVAILABLE = "LLM_UNAVAILABLE"
TIMEOUT = "TIMEOUT"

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
    # 다시 고른 이유 한 줄씩 (replan 프롬프트의 changes).
    # PlanResult에 칸이 없어 여기에 둔다 (계약 변경 요청 대기).
    replan_notes: list[str] = field(default_factory=list)
    trace: list[dict[str, Any]] = field(default_factory=list)  # 시도별 초안·실패 이유·다시 고른 코스
    replan_prompt_version: str = REPLAN_PROMPT_VERSION
    # 카드 글 (card_text). 계약 CourseCard에 summary 칸이 없어 summary는 여기에만 남긴다.
    # 코스 순서와 같은 순서. [{"index","title","summary"}]. 3장을 못 채웠으면 빈 목록.
    card_copy: list[dict[str, Any]] = field(default_factory=list)
    card_copy_source: str | None = None  # "llm" / "template"
    card_copy_calls: int = 0  # llm_calls에는 더하지 않는다 (코스 조합 호출 수와 따로 센다)
    card_copy_problems: list[str] = field(default_factory=list)
    card_copy_prompt_version: str = COPY_PROMPT_VERSION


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


def _in_both(plan: PlanDraft, kept: list[PlanDraft], by_id: dict[str, Candidate]) -> list[str]:
    """plan의 장소 중 kept의 모든 코스에 이미 있는 것 (맛집·카페는 뺀다)."""
    food = food_category()
    taken = set.intersection(*[{s.place_id for s in p.stops} for p in kept])
    ids = [s.place_id for s in plan.stops if s.place_id in taken]
    return [i for i in ids if food not in by_id[i].categories]


def _build_notes(need: int, kept: list[PlanDraft], problems: list[str]) -> str:
    lines = [f"[이전 라운드 결과 — 부족한 {need}개 코스만 새로 만들어 JSON으로만 답하라]"]
    if kept:
        lines.append("이미 통과한 코스(이 코스들과 장소가 겹치지 않게 만든다):")
        for p in kept:
            lines.append(f"- \"{p.title}\": " + ", ".join(s.place_id for s in p.stops))
    if problems:
        lines.append("통과하지 못한 이유:")
        lines.extend(problems)
    return "\n".join(lines)


def _replan_notes(problems: list[str]) -> str | None:
    """검증 밖의 이유(겹침·이전 답 형식 오류)를 다시 고르기 요청 뒤에 붙인다."""
    if not problems:
        return None
    return "[이전 라운드 메모]\n" + "\n".join(problems)


def _stops(plan: PlanDraft, names: dict[str, str]) -> list[dict[str, Any]]:
    return [
        {"place_id": s.place_id, "name": names.get(s.place_id), "stay_min": s.stay_min}
        for s in plan.stops
    ]


def render_trace(trace: list[dict[str, Any]]) -> str:
    """영상·README용 텍스트: AI 초안 → 검증 실패 이유 → 다시 고른 코스."""
    out: list[str] = []
    for t in trace:
        what = {"replan": "다시 고른 코스", "repair": "코드로 고친 코스",
                "ready": "미리 찾아 둔 코스"}.get(t["kind"], "AI 초안")
        head = f"[{t['round']}라운드] {what} \"{t['title']}\""
        if t["replaced_from"]:
            head += f" (\"{t['replaced_from']}\"를 고침)"
        out.append(head)
        stops = " → ".join(f"{s['name'] or s['place_id']}({s['stay_min']}분)" for s in t["stops"])
        out.append(f"  장소: {stops}")
        if t.get("reorder"):
            m = t["reorder"]
            before = " → ".join(s["name"] for s in m["before"])
            was = f"{m['before_move_min']}분" if m["before_passed"] else "원래 순서는 검증 실패"
            out.append(f"  순서 바꿈: {before} (이동 {was}) → 이동 {m['after_move_min']}분")
        for c in t["changes"]:
            out.append(f"  바꾼 이유: {c}")
        if t["passed"]:
            out.append("  검증: 통과")
            if t["note"]:
                out.append(f"    - {t['note']}")
        else:
            out.append("  검증: 실패")
            for f in t["failures"]:
                where = f" ({f['place_id']})" if f["place_id"] else ""
                out.append(f"    - [{f['rule']}] {f['message_ko']}{where} → {f['fix_hint']}")
            if t["note"]:
                out.append(f"    - {t['note']}")
    return "\n".join(out)


def _resolve_plan_count(plan_count: int | None) -> int:
    if plan_count is None:
        return PLAN_COUNT
    if isinstance(plan_count, bool) or not 1 <= plan_count <= PLAN_COUNT:
        raise ValueError(f"plan_count는 1~{PLAN_COUNT}이어야 한다 (받은 값 {plan_count!r})")
    return plan_count


def _ready_plan(
    ready: list[PlanDraft], kept: list[PlanDraft], by_id: dict[str, Candidate], tools: AgentTools,
    want: int, max_overlap: float, deadline: float,
) -> tuple[PlanDraft, ValidationResult, dict[str, Any] | None] | None:
    """미리 찾아 둔 코스 중 지금 검증을 통과하고, 이미 고른 코스와 겹치지 않는 첫 번째. 없으면 None."""
    for plan in ready:
        if any(s.place_id not in by_id for s in plan.stops) or _too_similar(plan, kept, max_overlap):
            continue
        if want == PLAN_COUNT and len(kept) == want - 1 and _in_both(plan, kept, by_id):
            continue
        try:
            best = choose_order(
                plan, tools.validate_plan(plan), by_id, tools.validate_plan,
                kept_last_ids=frozenset(p.stops[-1].place_id for p in kept), deadline=deadline,
            )
        except Exception as e:  # 이 코스만 버린다
            log.warning("찾아 둔 코스 검증 오류 (%s): %s", plan.title, e)
            continue
        if best.check.passed:
            return best.plan, best.check, best.reorder
    return None


def _replan_all(
    request: GenerateRequest,
    candidates: list[Candidate],
    to_fix: list[tuple[PlanDraft, ValidationResult]],
    passed: list[PlanDraft],
    *,
    client: LLMClient | None,
    notes: str | None,
    prompt_version: str | None,
    concurrent: bool = False,
    deadline: float | None = None,
) -> list[ReplanResult]:
    """떨어진 코스들을 한꺼번에 다시 고른다. 결과는 to_fix 순서 그대로다.

    한 라운드의 다시 고르기들은 서로의 답을 쓰지 않아 동시에 불러도 프롬프트가 같다. 차례로 부르면
    같은 지역 3개가 두 번 떨어질 때 LLM 답을 7번 차례로 기다려 60초를 넘겼다 (동시에 부르면 3번).
    client를 받으면(테스트·점검) 여러 스레드에서 써도 되는지 알 수 없어 차례로 부르고, 네트워크·설정
    오류가 나면 거기서 멈춘다. client가 없으면(서버) 호출마다 새 클라이언트를 만들어 겹치지 않는다.
    concurrent=True면 client를 받아도 동시에 부른다 (eval이 서버와 같은 조건으로 잴 때만. 그 client는
    여러 스레드에서 불러도 되는 것이어야 한다).
    """

    def one(item: tuple[PlanDraft, ValidationResult]) -> ReplanResult:
        return replan_plan(
            request, candidates, item[0], item[1], passed,
            client=client, notes=notes, prompt_version=prompt_version, deadline=deadline,
        )

    if (client is None or concurrent) and len(to_fix) > 1:
        with ThreadPoolExecutor(max_workers=len(to_fix)) as pool:
            return list(pool.map(one, to_fix))
    out: list[ReplanResult] = []
    for item in to_fix:
        out.append(one(item))
        if out[-1].error_kind in ("config", "transport"):
            break
    return out


def run_generation(
    request: GenerateRequest,
    tools: AgentTools,
    *,
    client: LLMClient | None = None,
    deadline_sec: float | None = None,
    examples: list[ExampleCourse] | None = None,
    exclude_example_codes: frozenset[str] = frozenset(),
    prompt_version: str | None = None,
    plan_count: int | None = None,
    concurrent_replan: bool = False,
    quick_repair: bool = True,
    ready: list[PlanDraft] | None = None,
) -> GenerationRun:
    """prompt_version: 코스 고르기 프롬프트 버전. None이면 prompt.DEFAULT_PROMPT_VERSION (서버 기본값).
    plan_count: 만들 코스 수(1~PLAN_COUNT). None이면 PLAN_COUNT. 벗어나면 ValueError.
    여러 스레드에서 동시에 불러도 된다 (함수 안 값은 모두 지역 변수, 모듈 공유 값은 읽기 전용).
    examples: 서버가 읽어 준 예시 코스(place_id 기준).
    None이면 db/seed/example_courses.json을 이름으로 맞춘다.
    exclude_example_codes: eval 홀드아웃에 든 예시 코스 code (few-shot에 쓰지 않는다).
    concurrent_replan: True면 client를 넘겨도 떨어진 코스를 동시에 다시 고른다 (eval이 서버와 같은 조건으로
    잴 때. client는 여러 스레드에서 써도 돼야 한다). 서버(client 없음)와 기본값(False)의 동작은 그대로다.
    quick_repair: 떨어진 안을 AI에 다시 묻기 전에 코드로 고쳐 본다. False면 바로 AI에 묻는다 (AI만 잴 때).
    ready: 서버가 그 지역에서 찾아 둔 코스. 고쳐도 안 되는 안은 AI에 다시 묻지 않고 이 코스로 바꾼다.
    """
    want = _resolve_plan_count(plan_count)
    pset = prompt_set(prompt_version)  # 모르는 버전이면 여기서 바로 ValueError
    cfg = rules()
    max_rounds = int(cfg["max_retries"])
    max_overlap = float(cfg["max_overlap_ratio"])
    limit = deadline_sec if deadline_sec is not None else float(cfg["generate_timeout_sec"])
    started = time.monotonic()
    deadline = started + limit
    # 코스 LLM 호출은 이때까지 끝낸다. 서버가 시간 초과로 이미 통과한 코스를 버리지 않게 여유를 둔다
    call_deadline = deadline - float(cfg["course_deadline_margin_sec"])
    longest_round = 0.0  # 지금까지 가장 오래 걸린 라운드(초). 새 라운드가 마감 안에 끝날 여유가 있는지 본다
    _, place_count = intensity_info(request.intensity)

    seed = resolve_seed(request.seed)
    candidates: list[Candidate] = shuffle_candidates(tools.list_candidates(request), seed)
    region = candidates[0].region if candidates else None
    state: dict[str, Any] = {"llm_calls": 0, "unresolved": [], "trace": [], "replan_notes": []}

    def finish(
        kept: list[tuple[PlanDraft, ValidationResult]],
        failures: list[ValidationResult],
        rounds: int,
        reason: tuple[str, str] | None,
    ) -> GenerationRun:
        ok = len(kept) == want
        if ok:
            reason = None
        plans = [p for p, _ in kept]
        checks = [c for _, c in kept]
        copy_log: dict[str, Any] = {}
        if ok:  # 필요한 수가 다 통과한 뒤에만 카드 글을 붙인다. 실패해도 코스는 그대로 (템플릿 글)
            copy = make_card_copies(
                request, plans, candidates, client=client, deadline=deadline, seed=seed
            )
            plans = apply_titles(plans, copy.cards)
            copy_log = {
                "card_copy": [c.model_dump() for c in copy.cards],
                "card_copy_source": copy.source,
                "card_copy_calls": copy.calls,
                "card_copy_problems": copy.problems,
            }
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
            prompt_version=pset.version,
            replan_prompt_version=pset.replan_version,
            seed=seed,
            reason=reason[0] if reason else None,
            reason_ko=reason[1] if reason else None,
            unresolved=state["unresolved"],
            replan_notes=state["replan_notes"],
            trace=state["trace"],
            **copy_log,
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
    pending: list[tuple[PlanDraft, ValidationResult]] = []  # 다음 라운드에 다시 고를 안 (+ 떨어진 검증 결과)
    problems: list[str] = []  # 다음 라운드 메모에 넣을 검증 밖의 이유
    # 세 코스 겹침에만 걸린 첫 코스: (안, 검증 결과, 고친 이유, trace 항목)
    spare: tuple[PlanDraft, ValidationResult, list[str], dict[str, Any]] | None = None
    rounds = 0
    reason: tuple[str, str] | None = None
    names = {c.place_id: c.name for c in candidates}
    by_id = {c.place_id: c for c in candidates}
    # 분위기는 3개 기준으로 정하고 앞에서 want개만 쓴다 (같은 seed면 3개일 때의 앞 분위기와 같다)
    themes = plan_themes(candidates, seed, PLAN_COUNT, place_count)[:want]
    taken_themes: set[int] = set()  # 통과한 코스가 맡은 분위기 번호 (코스의 실제 카테고리 구성으로 정한다)
    pool = examples if examples is not None else load_seed_examples(candidates)
    shot = render_example(
        pick_example(pool, candidates, seed, exclude_example_codes), candidates
    )

    def record(
        plan: PlanDraft,
        check: ValidationResult | None,
        *,
        kind: str,
        replaced_from: str | None = None,
        changes: list[str] | None = None,
        note: str | None = None,
        reorder: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        entry = {
            "round": rounds,
            # compose(AI 초안) / replan(다시 고른 코스) / repair(코드로 고친 코스) / ready(찾아 둔 코스)
            "kind": kind,
            "title": plan.title,
            "stops": _stops(plan, names),
            "passed": bool(check and check.passed and note is None),
            "failures": [f.model_dump(mode="json") for f in check.failures] if check else [],
            "replaced_from": replaced_from,
            "changes": changes or [],
            "note": note,
        }
        if reorder:
            entry["reorder"] = reorder
        state["trace"].append(entry)
        log.info("generation trace: %s", json.dumps(entry, ensure_ascii=False))
        return entry

    while rounds < max_rounds and len(kept) < want:
        if rounds and deadline - time.monotonic() <= longest_round:
            reason = (TIMEOUT, "생성 제한 시간이 다 되어 더 다시 고르지 않았다")
            break
        rounds += 1
        round_start = time.monotonic()
        need = want - len(kept)
        prev_problems, problems = problems, []
        to_fix, pending = pending[:need], []
        # 라운드 시작 때 비어 있는 분위기
        open_themes = [i for i in range(len(themes)) if i not in taken_themes]
        # (안, 고친 원본 안·실패 결과·고친 이유 | None)
        drafts: list[tuple[PlanDraft, tuple[PlanDraft, ValidationResult, list[str]] | None]] = []

        redone = _replan_all(  # 1) 떨어진 코스만 다시 고른다
            request, candidates, to_fix, [p for p, _ in kept],
            client=client, notes=_replan_notes(prev_problems), prompt_version=pset.version,
            concurrent=concurrent_replan, deadline=call_deadline,
        )
        state["llm_calls"] += sum(rr.attempts for rr in redone)
        for (failed, fail_check), rr in zip(to_fix, redone, strict=False):  # 오류로 멈추면 redone이 짧다
            state["unresolved"] = rr.unresolved
            if rr.ok and rr.plan is not None:
                drafts.append((rr.plan, (failed, fail_check, rr.changes)))
            elif rr.error_kind in ("config", "transport"):
                reason = (LLM_UNAVAILABLE, f"LLM을 쓸 수 없다: {rr.error}")
                break
            else:  # 형식 오류: 이 자리는 다음 라운드에 compose_plans로 새로 받는다 (자리가 막히지 않게)
                problems.append(f"- 이전 답을 쓸 수 없었다: {rr.error}")
        if reason:
            break

        fresh = need - len(to_fix)  # 2) 아직 받지 못한 자리만 새로 조합한다 (1라운드는 필요한 수 전부)
        if fresh > 0:
            notes = _build_notes(fresh, [p for p, _ in kept], prev_problems) if rounds > 1 else None
            extra = {
                "plan_count": str(fresh),
                "seed": str(seed),
                "plan_themes": render_themes([themes[i] for i in open_themes]),
            }
            if shot:
                extra["few_shot_examples"] = shot
            composed = compose_plans(
                request, candidates, client=client, extra=extra, notes=notes, prompt_version=pset.version,
                deadline=call_deadline,
            )
            state["llm_calls"] += composed.attempts
            state["unresolved"] = composed.unresolved
            if composed.ok:
                drafts.extend((p, None) for p in composed.plans)
            elif composed.error_kind in ("config", "transport"):
                reason = (LLM_UNAVAILABLE, f"LLM을 쓸 수 없다: {composed.error}")
                break
            else:
                problems.append(f"- 이전 답을 쓸 수 없었다: {composed.error}")

        round_failures: list[ValidationResult] = []
        for plan, origin in drafts:  # 3) 검증
            if len(kept) >= want:
                break
            kind = "replan" if origin else "compose"
            src = origin[0].title if origin else None
            changes = origin[2] if origin else None
            try:
                check = tools.validate_plan(plan)
            except Exception as e:  # 도구 하나가 실패해도 다른 안은 계속 본다
                log.warning("validate_plan 오류 (%s): %s", plan.title, e)
                problems.append(f"- \"{plan.title}\": 검증하지 못했다({e}) → 다른 후보로 바꾼다")
                note = f"검증하지 못했다({e})"
                record(plan, None, kind=kind, replaced_from=src, changes=changes, note=note)
                if origin:
                    pending.append((origin[0], origin[1]))
                continue
            choice = choose_order(
                plan, check, by_id, tools.validate_plan,
                kept_last_ids=frozenset(p.stops[-1].place_id for p, _ in kept), deadline=deadline,
            )
            plan, check, moved = choice.plan, choice.check, choice.reorder
            if not check.passed:
                record(plan, check, kind=kind, replaced_from=src, changes=changes)
                others = [*(p for p, _ in kept), *(p for p, _ in drafts if p.stops != choice.plan.stops)]
                fixed = repair_plan(
                    plan, check, by_id, tools.validate_plan, request.intensity,
                    kept_last_ids=frozenset(p.stops[-1].place_id for p, _ in kept),
                    avoid_ids=frozenset(s.place_id for p in others for s in p.stops), deadline=deadline,
                ) if quick_repair else None
                if fixed is not None:
                    kind, src, changes = "repair", plan.title, [*(changes or []), *fixed.changes]
                    plan, check, moved = fixed.plan, fixed.check, fixed.reorder
                else:
                    found = _ready_plan(
                        ready or [], [p for p, _ in kept], by_id, tools, want, max_overlap, deadline
                    )
                    if found is None:
                        round_failures.append(check)
                        pending.append((plan, check))
                        continue
                    why = check.failures[0].message_ko if check.failures else "검증에서 떨어짐"
                    kind, src, changes = "ready", plan.title, [f"미리 찾아 둔 코스로 바꿈 ({why})"]
                    plan, check, moved = found
            twin = _too_similar(plan, [p for p, _ in kept], max_overlap)
            if twin is not None:
                msg = f"통과했지만 \"{twin.title}\"와 장소가 너무 겹친다"
                problems.append(f"- \"{plan.title}\": {msg} → 다른 장소로 구성한다")
                pending.append((plan, check))
                record(plan, check, kind=kind, replaced_from=src, changes=changes, note=msg, reorder=moved)
                continue
            shared = (
                _in_both(plan, [p for p, _ in kept], by_id)
                if want == PLAN_COUNT and len(kept) == want - 1
                else []
            )
            if shared:
                what = ", ".join(f"{names[i]}({i})" for i in shared)
                msg = f"통과했지만 {what}이(가) 이미 두 코스에 있으니 다른 장소로 바꾼다"
                problems.append(f"- \"{plan.title}\": {msg}")
                pending.insert(0, (plan, check))  # 다른 떨어진 코스보다 먼저 다시 고른다
                entry = record(
                    plan, check, kind=kind, replaced_from=src, changes=changes, note=msg, reorder=moved
                )
                entry["spare"] = "held"
                spare = spare or (plan, check, changes or [], entry)
                continue
            kept.append((plan, check))
            record(plan, check, kind=kind, replaced_from=src, changes=changes, reorder=moved)
            state["replan_notes"].extend(changes or [])  # 실제로 kept에 들어간 교체만 이유를 남긴다
            taken_themes.add(match_theme(plan, candidates, themes, set(open_themes)))
        if drafts:  # 안을 받은 라운드는 그 라운드의 실제 검증 실패로 바꾼다 (겹침·검증기 예외뿐이면 빈 목록)
            failures = round_failures
        longest_round = max(longest_round, time.monotonic() - round_start)

    # 셋째 자리를 끝내 못 채웠으면 (횟수·시간·LLM 오류) 예비를 넣는다. 검증은 이미 통과한 코스다
    if spare and len(kept) == want - 1 and not _too_similar(spare[0], [p for p, _ in kept], max_overlap):
        plan, check, changes, entry = spare
        kept.append((plan, check))
        state["replan_notes"].extend(changes)
        entry.update(passed=True, spare="used", note=f"{entry['note']} → 바꾼 코스를 못 받아 예비로 넣었다")
        log.info("generation spare used: %s", json.dumps(entry, ensure_ascii=False))
        reason = None

    if len(kept) < want and reason is None:
        msg = f"{rounds}번 다시 골랐지만 통과한 코스가 {len(kept)}개뿐이다 (장소 풀이 작거나 조건이 빡빡함)"
        if problems:  # 마지막 라운드에 검증 실패 말고 겹침·검증기 예외·형식 오류가 있었으면 이유를 남긴다
            msg += " / 마지막 라운드: " + " ".join(p.removeprefix("- ") for p in problems)
        reason = (NO_PASS, msg)
    return finish(kept, failures, rounds, reason)


def generate_courses(
    request: GenerateRequest,
    tools: AgentTools,
    *,
    client: LLMClient | None = None,
    examples: list[ExampleCourse] | None = None,
    exclude_example_codes: frozenset[str] = frozenset(),
    plan_count: int | None = None,
) -> PlanResult:
    """서버 B7이 부르는 진입점. 기록 칸(seed 포함)이 필요하면 run_generation()을 쓴다.
    plan_count: 만들 코스 수(1~PLAN_COUNT). None이면 PLAN_COUNT."""
    return run_generation(
        request,
        tools,
        client=client,
        examples=examples,
        exclude_example_codes=exclude_example_codes,
        plan_count=plan_count,
    ).result
