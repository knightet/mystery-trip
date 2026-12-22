"""검증에서 떨어진 코스 하나만 다시 고르기 (A4). 프롬프트: prompts/course_replan.v1.md

- 통과한 코스는 건드리지 않는다. 호출하는 쪽(pipeline)이 실패한 안마다 replan_plan을 한 번씩 부른다.
- 시간·돈·막차 계산은 하지 않는다. 고칠 방법은 validator가 준 fix_hint를 그대로 프롬프트에 넣는다.
- 형식·후보 검사에 실패하면 이유를 붙여 다시 묻는다. 이 안쪽 재요청 횟수는 compose_plans와 같이
  rules.json max_retries를 쓴다 (pipeline의 '총 라운드 수'와는 따로 센다).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime

from agent_io import Candidate, GenerateRequest, PlanDraft, ValidationResult
from pydantic import BaseModel, ConfigDict, Field

from app.agent.llm import OUT_OF_TIME, LLMClient, LLMError, call_timeout, complete_json
from app.agent.planner import PlannerPlan, check_plans
from app.agent.prompt import (
    build_values,
    candidates_json,
    fill,
    load_templates,
    prompt_set,
    unresolved_names,
)
from app.clock import KST
from app.config import rules

REPLAN_PROMPT_FILE = prompt_set().replan_file  # 기본 버전의 다시 고르기 프롬프트
REPLAN_PROMPT_VERSION = prompt_set().replan_version

# 이 힌트로 떨어진 장소는 후보에서 뺀다. REORDER·SHORTEN_STAY·START_EARLIER는 장소를 그대로 둔다.
_DROP_HINTS = {"REPLACE_PLACE", "DROP_PLACE"}


class ReplanOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan: PlannerPlan
    changes: list[str] = Field(default_factory=list)


@dataclass
class ReplanResult:
    ok: bool
    plan: PlanDraft | None = None
    changes: list[str] = field(default_factory=list)
    error: str | None = None
    error_kind: str | None = None  # LLMError.kind 또는 'check'·'deadline'
    attempts: int = 0  # 이 호출 안의 LLM 호출 수
    unresolved: list[str] = field(default_factory=list)


def dropped_place_ids(failure: ValidationResult) -> set[str]:
    """다시 고를 때 후보에서 빼는 place_id (바꿔야 하는 장소)."""
    return {f.place_id for f in failure.failures if f.place_id and f.fix_hint in _DROP_HINTS}


def _dump(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def failed_plan_json(plan: PlanDraft, names: dict[str, str]) -> str:
    return _dump(
        {
            "region": plan.region,
            "title": plan.title,
            "stops": [
                {"place_id": s.place_id, "name": names.get(s.place_id), "stay_min": s.stay_min}
                for s in plan.stops
            ],
        }
    )


def failures_json(failure: ValidationResult) -> str:
    return _dump(
        [
            {"rule": f.rule, "place_id": f.place_id, "message_ko": f.message_ko, "fix_hint": f.fix_hint}
            for f in failure.failures
        ]
    )


def _hm(t: datetime) -> str:
    return t.astimezone(KST).strftime("%H:%M")


def timetable_text(failure: ValidationResult, names: dict[str, str]) -> str:
    """떨어진 코스의 timeline·leave_last_place_by를 이름과 함께 글로 옮긴다 (시각 계산 없음)."""
    timeline = getattr(failure, "timeline", None) or []
    if not timeline:
        return "(시간표 없음)"

    def nm(pid: str | None) -> str:
        return names.get(pid, pid) if pid else "?"

    lines = []
    for t in timeline:
        if t.kind == "STAY":
            lines.append(f"- 머묾 {nm(t.place_id)}: {_hm(t.start_at)} 도착 ~ {_hm(t.end_at)} 끝")
        else:
            move = f"{nm(t.from_id)} → {nm(t.to_id)}"
            lines.append(f"- 이동 {move}: {_hm(t.start_at)} 출발 ~ {_hm(t.end_at)} 도착")
    leave = getattr(failure, "leave_last_place_by", None)
    if leave is not None:
        lines.append(f"- 마지막 장소에서 나와야 하는 시각: {_hm(leave)}")
    return "\n".join(lines)


def passed_plans_json(passed: list[PlanDraft]) -> str:
    return _dump([{"title": p.title, "place_ids": [s.place_id for s in p.stops]} for p in passed])


def replan_plan(
    request: GenerateRequest,
    candidates: list[Candidate],
    failed: PlanDraft,
    failure: ValidationResult,
    passed: list[PlanDraft],
    *,
    client: LLMClient | None = None,
    notes: str | None = None,
    prompt_version: str | None = None,
    deadline: float | None = None,
) -> ReplanResult:
    """failed 코스를 failure의 이유대로 고친 한 안을 받는다. 못 받으면 ok=False와 이유.

    candidates: 그 지역 전체 후보. 여기서 바꿔야 하는 장소를 빼고 LLM에 보낸다.
    notes: 겹침 같은 검증 밖의 이유(pipeline이 만든다). 사용자 프롬프트 뒤에 붙는다.
    deadline: time.monotonic() 기준 마감. 있으면 호출마다 남은 시간으로 제한을 주고, 시간이 모자라면
    error_kind="deadline"로 멈춘다. 없으면 지금까지처럼 호출 제한은 rules.json 값이다.
    """
    regions = {c.region for c in candidates}
    if len(regions) != 1:
        return ReplanResult(ok=False, error=f"후보는 지역 1곳이어야 한다 (받은 지역 {len(regions)}곳)")
    region = regions.pop()

    usable = [c for c in candidates if c.place_id not in dropped_place_ids(failure)]
    names = {c.place_id: c.name for c in candidates}
    ps = prompt_set(prompt_version)
    values = build_values(request, usable, region)
    values.update(
        {
            "failed_plan_json": failed_plan_json(failed, names),
            "failures_json": failures_json(failure),
            "failed_timetable": timetable_text(failure, names),
            "passed_plans_json": passed_plans_json(passed),
            "candidates_json": candidates_json(usable, ps.candidate_fields),
        }
    )
    system_tpl, user_tpl = load_templates(ps.replan_file)
    system, user_base = fill(system_tpl, values), fill(user_tpl, values)
    unresolved = unresolved_names(system, user_base)
    place_count = int(values["place_count"])
    if notes:
        user_base = f"{user_base}\n\n{notes}"

    max_attempts = int(rules()["max_retries"])
    user = user_base
    last_error, last_kind = "알 수 없는 오류", "check"
    attempt = 0
    while attempt < max_attempts:
        timeout = call_timeout(deadline)
        if timeout == OUT_OF_TIME:
            last_error, last_kind = "남은 시간이 모자라 더 묻지 않았다", "deadline"
            break
        attempt += 1
        out = complete_json(system, user, ReplanOutput, client=client, timeout_sec=timeout)
        if isinstance(out, LLMError):
            last_error, last_kind = out.message, out.kind
            if out.kind in ("config", "transport"):
                break  # 다시 물어도 소용없다
            problems = [out.message]
        else:
            # usable(바꿔야 하는 장소를 뺀 후보)에 없는 place_id는 후보 밖으로 본다
            problems = check_plans([out.plan], usable, region, place_count)
            if not problems:
                return ReplanResult(
                    ok=True,
                    plan=PlanDraft(region=out.plan.region, title=out.plan.title, stops=out.plan.stops),
                    changes=[c.strip() for c in out.changes if c.strip()],
                    attempts=attempt,
                    unresolved=unresolved,
                )
            last_error, last_kind = "; ".join(problems), "check"
        lines = "\n".join(f"- {p}" for p in problems)
        user = f"{user_base}\n\n[이전 답의 문제 — 고쳐서 JSON만 다시 답하라]\n{lines}"
    return ReplanResult(
        ok=False, error=last_error, error_kind=last_kind, attempts=attempt, unresolved=unresolved
    )
