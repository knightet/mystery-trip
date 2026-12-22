"""가짜 도구 묶음. app.services.tools.CourseTools(B7)와 메서드 이름·입출력이 같다 (agent_io 모양).

실제 DB·validator·교통 API는 쓰지 않는다. 규칙은 세 개뿐이다:
- 후보에 없거나 코스에 두 번 나오는 place_id → POOL 실패
- closed_on={요일: {place_id}} 에 든 장소가 그 요일 코스에 있으면 → CLOSED 실패 (예: {"월": {id}})
- 그 밖에는 통과. timeline·cost는 유효한 모양으로만 만든다 (시간·돈 계산은 흉내일 뿐).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any

from agent_io import (
    Candidate,
    GenerateRequest,
    PlanDraft,
    TimelineItem,
    TravelLeg,
    ValidationCost,
    ValidationFailure,
    ValidationResult,
)

from app.config import rules

WEEKDAYS = "월화수목금토일"
FAKE_MOVE_MIN = 15
FAKE_FARE = 1500


@dataclass
class FakeTools:
    request: GenerateRequest
    candidates: list[Candidate]
    closed_on: dict[str, set[str]] = field(default_factory=dict)
    validated: list[PlanDraft] = field(default_factory=list)  # validate_plan에 들어온 안 (호출 기록)
    listed: int = 0
    always_fail: bool = False  # True면 첫 장소를 CLOSED로 만들어 항상 실패
    # place_id → (rule, fix_hint): 그 장소가 코스에 있으면 그 이유로 실패 (예: {"id": ("HOURS", "REORDER")})
    fail_places: dict[str, tuple[str, str]] = field(default_factory=dict)
    # (rule, fix_hint): 코스마다 place_id 없이 항상 실패 (예: 귀가 시간 → SHORTEN_STAY)
    fail_all: tuple[str, str] | None = None
    # 서버 CourseTools.data의 교통편 시각표 (generate._for_ai가 읽는다). 기본은 없음 → 시각을 바꾸지 않는다
    data: Any = field(default_factory=lambda: SimpleNamespace(outbound=None, inbound=None))

    # ---- AgentTools
    def list_candidates(self, request: GenerateRequest) -> list[Candidate]:
        self.listed += 1
        return list(self.candidates)

    def get_travel(self, from_id: str, to_id: str, depart_at: datetime) -> TravelLeg:
        return TravelLeg(
            from_id=from_id,
            to_id=to_id,
            mode="walk",
            minutes=FAKE_MOVE_MIN,
            distance_m=1000,
            fare=0,
            depart_at=depart_at,
            arrive_at=depart_at + timedelta(minutes=FAKE_MOVE_MIN),
            provider="estimate",
            is_estimate=True,
        )

    def validate_plan(self, plan: PlanDraft) -> ValidationResult:
        self.validated.append(plan)
        by_id = {c.place_id: c for c in self.candidates}
        weekday = WEEKDAYS[self.request.trip_date.weekday()]
        failures: list[ValidationFailure] = []
        seen: set[str] = set()
        for stop in plan.stops:
            pid = stop.place_id
            if pid not in by_id or pid in seen:
                failures.append(
                    ValidationFailure(
                        rule="POOL", place_id=pid, message_ko=f"{pid}은(는) 쓸 수 없는 장소다",
                        fix_hint="REPLACE_PLACE",
                    )
                )
            elif pid in self.closed_on.get(weekday, set()) or (
                self.always_fail and pid == plan.stops[0].place_id
            ):
                failures.append(
                    ValidationFailure(
                        rule="CLOSED", place_id=pid,
                        message_ko=f"{by_id[pid].name}은(는) {weekday}요일 휴무다",
                        fix_hint="REPLACE_PLACE",
                    )
                )
            elif pid in self.fail_places:
                rule, hint = self.fail_places[pid]
                failures.append(
                    ValidationFailure(
                        rule=rule, place_id=pid, message_ko=f"{by_id[pid].name}: {rule} 실패", fix_hint=hint
                    )
                )
            seen.add(pid)
        if self.fail_all:
            rule, hint = self.fail_all
            failures.append(
                ValidationFailure(rule=rule, place_id=None, message_ko=f"{rule} 실패", fix_hint=hint)
            )
        return self._result(plan, by_id, failures)

    # ---- 유효한 ValidationResult 만들기
    def _result(
        self, plan: PlanDraft, by_id: dict[str, Candidate], failures: list[ValidationFailure]
    ) -> ValidationResult:
        at = self.request.depart_after
        timeline: list[TimelineItem] = []
        admission = 0
        prev: str | None = None
        for stop in plan.stops:
            if prev is not None:
                end = at + timedelta(minutes=FAKE_MOVE_MIN)
                timeline.append(
                    TimelineItem(kind="MOVE", from_id=prev, to_id=stop.place_id, mode="walk",
                                 start_at=at, end_at=end, is_estimate=True)
                )
                at = end
            end = at + timedelta(minutes=stop.stay_min)
            timeline.append(
                TimelineItem(kind="STAY", place_id=stop.place_id, start_at=at, end_at=end, is_estimate=False)
            )
            at = end
            prev = stop.place_id
            admission += by_id[stop.place_id].fee_adult if stop.place_id in by_id else 0
        transit = FAKE_FARE * max(0, len(plan.stops) - 1)
        leave_by = min(self.request.return_by, at) if failures else at
        alert = leave_by - timedelta(minutes=int(rules()["return_alert_lead_min"]))
        return ValidationResult(
            passed=not failures,
            failures=failures,
            timeline=timeline,
            cost=ValidationCost(transit=transit, admission=admission, food_estimate=0,
                                total=transit + admission, is_estimate=True),
            leave_last_place_by=leave_by,
            return_alert_at=alert,
        )
