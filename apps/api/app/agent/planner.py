"""코스 고르기(LLM 조합) 한 번의 호출. 검증(validate_plan)과 재조합 루프는 pipeline(A2)이 맡는다.

LLM 답이 형식에 안 맞거나 후보에 없는 place_id가 있으면 버리고 이유를 붙여 다시 묻는다
(최대 rules.json max_retries번).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from agent_io import Candidate, GenerateRequest, PlanDraft
from pydantic import BaseModel, ConfigDict, Field

from app.agent.llm import OUT_OF_TIME, LLMClient, LLMError, call_timeout, complete_json
from app.agent.prompt import render_prompts
from app.config import load, rules


class PlannerPlan(PlanDraft):
    """LLM이 내는 한 안. PlanDraft에 로그용 focus만 더한다 (focus는 PlanDraft에 넣지 않는다)."""

    focus: list[str] = Field(default_factory=list)


class PlannerOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plans: list[PlannerPlan] = Field(min_length=1)


@dataclass
class PlannerResult:
    ok: bool
    plans: list[PlanDraft] = field(default_factory=list)
    focus: list[list[str]] = field(default_factory=list)  # 로그용. plans와 같은 순서
    error: str | None = None
    # LLMError.kind(config·transport·json·schema), 'check'(후보·장소 수 검사), 'deadline'(마감이 모자람)
    error_kind: str | None = None
    attempts: int = 0
    unresolved: list[str] = field(default_factory=list)  # 채우지 못한 프롬프트 자리


def food_category() -> str:
    """맛집·카페 카테고리 이름 (categories.json의 food_cafe)."""
    return next(c["name_ko"] for c in load("categories.json")["categories"] if c["code"] == "food_cafe")


def check_plans(
    plans: list[PlannerPlan], candidates: list[Candidate], region: str, place_count: int
) -> list[str]:
    """스키마로 못 잡는 문제: 후보에 없는 place_id, 다른 지역, 중복, 장소 수, 식사 개수."""
    known = {c.place_id for c in candidates}
    food = food_category()
    food_ids = {c.place_id for c in candidates if food in c.categories}
    meal_min = int(rules()["meal_count_min"])
    problems: list[str] = []
    for i, plan in enumerate(plans, start=1):
        ids = [s.place_id for s in plan.stops]
        unknown = [p for p in ids if p not in known]
        if unknown:
            problems.append(f"{i}번 코스에 후보에 없는 place_id가 있다: {', '.join(unknown)}")
        if len(set(ids)) != len(ids):
            problems.append(f"{i}번 코스에 같은 장소가 두 번 있다")
        if len(ids) != place_count:
            problems.append(f"{i}번 코스의 장소가 {len(ids)}곳이다 (정확히 {place_count}곳이어야 한다)")
        meals = len({p for p in ids if p in food_ids})
        if meals < meal_min:
            problems.append(f"{i}번 코스에 {food}가 {meals}곳이다 ({meal_min}곳 이상이어야 한다)")
        if plan.region != region:
            problems.append(f"{i}번 코스의 region이 '{plan.region}'이다 ('{region}'이어야 한다)")
    return problems


def compose_plans(
    request: GenerateRequest,
    candidates: list[Candidate],
    *,
    client: LLMClient | None = None,
    extra: dict[str, str] | None = None,
    notes: str | None = None,
    prompt_version: str | None = None,
    deadline: float | None = None,
) -> PlannerResult:
    """후보(지역 1곳)로 코스 조합안을 받는다. 못 받으면 ok=False와 이유.

    notes: 검증 실패 이유 등 재조합 메모(pipeline이 만든다). 사용자 프롬프트 뒤에 붙는다.
    attempts는 이 호출 안의 LLM 호출 수(형식 재요청 포함)다.
    deadline: time.monotonic() 기준 마감. 있으면 호출마다 남은 시간으로 제한을 주고, 시간이 모자라면
    error_kind="deadline"로 멈춘다. 없으면 지금까지처럼 호출 제한은 rules.json 값이다.
    """
    regions = {c.region for c in candidates}
    if len(regions) != 1:
        return PlannerResult(ok=False, error=f"후보는 지역 1곳이어야 한다 (받은 지역 {len(regions)}곳)")
    region = regions.pop()

    prompt = render_prompts(request, candidates, region, extra, prompt_version)
    max_attempts = int(rules()["max_retries"])
    base_user = prompt.user if not notes else f"{prompt.user}\n\n{notes}"
    user = base_user
    last_error = "알 수 없는 오류"
    last_kind = "check"
    attempt = 0
    while attempt < max_attempts:
        timeout = call_timeout(deadline)
        if timeout == OUT_OF_TIME:
            last_error, last_kind = "남은 시간이 모자라 더 묻지 않았다", "deadline"
            break
        attempt += 1
        out = complete_json(prompt.system, user, PlannerOutput, client=client, timeout_sec=timeout)
        if isinstance(out, LLMError):
            last_error = out.message
            last_kind = out.kind
            if out.kind in ("config", "transport"):
                break  # 다시 물어도 소용없다
            problems = [out.message]
        else:
            problems = check_plans(out.plans, candidates, region, prompt.place_count)
            if not problems:
                return PlannerResult(
                    ok=True,
                    plans=[PlanDraft(region=p.region, title=p.title, stops=p.stops) for p in out.plans],
                    focus=[p.focus for p in out.plans],
                    attempts=attempt,
                    unresolved=prompt.unresolved,
                )
            last_error = "; ".join(problems)
            last_kind = "check"
        lines = "\n".join(f"- {p}" for p in problems)
        user = f"{base_user}\n\n[이전 답의 문제 — 고쳐서 JSON만 다시 답하라]\n{lines}"
    return PlannerResult(
        ok=False, error=last_error, error_kind=last_kind, attempts=attempt, unresolved=prompt.unresolved
    )
