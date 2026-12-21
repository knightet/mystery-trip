"""코스 카드 직렬화 — 공개 방식별 숨김은 여기 serialize_card 한 곳에서만 한다 (reveal-rules 스킬).

- FULL: places(이름·카테고리·순서)   PARTIAL: category_sequence만   RANDOM: 둘 다 키 없음
- 세 방식 모두: 지역, 비용(교통 + 이용료, 식비 없음), 걸리는 시간, 출발 터미널·탈 버스, 귀가 시각
- PARTIAL·RANDOM 제목에 장소 이름이 들어 있으면 중립 제목으로 바꾼다
"""

from __future__ import annotations

from agent_io import PlanDraft, RevealMode, ValidationResult

from app.clock import KST
from app.repo.places import Place, TransitRoute
from app.validator.engine import terminal_key


def _iso(dt) -> str:
    return dt.astimezone(KST).isoformat()


def name_parts(name: str) -> set[str]:
    """제목에 새면 안 되는 이름 조각: 전체, 괄호 앞, 첫 낱말(3자 이상). 예) '성심당 본점' → 성심당."""
    parts = {name.strip()}
    head = name.split("(")[0].strip()
    parts.add(head)
    first = head.split()[0] if head.split() else ""
    if len(first) >= 3:
        parts.add(first)
    return {p for p in parts if p}


def safe_title(title: str, region: str, index: int, names: list[str], mode: RevealMode) -> str:
    if mode == "FULL":
        return title
    if any(part in title for n in names for part in name_parts(n)):
        return f"{region} 미스터리 코스 {index + 1}"
    return title


def serialize_card(
    index: int,
    plan: PlanDraft,
    check: ValidationResult,
    mode: RevealMode,
    places: dict[str, Place],
    outbound: TransitRoute | None = None,
    inbound: TransitRoute | None = None,
) -> dict:
    """계약 CourseCard (openapi). check는 이 plan의 통과한 ValidationResult."""
    stops = [(i, s, places[s.place_id]) for i, s in enumerate(plan.stops, start=1)]
    names = [p.name for _, _, p in stops]
    card: dict = {"index": index, "title": safe_title(plan.title, plan.region, index, names, mode),
                  "region": plan.region}
    if mode == "FULL":
        card["places"] = [
            {"seq": i, "place_id": s.place_id, "name": p.name, "category": p.categories[0],
             "stay_min": s.stay_min}
            for i, s, p in stops
        ]
    elif mode == "PARTIAL":
        card["category_sequence"] = [p.categories[0] for _, _, p in stops]

    tl = check.timeline
    moves = [t for t in tl if t.kind == "MOVE"]
    out_leg = None
    if outbound is not None:
        out_leg = next((t for t in moves if t.from_id == terminal_key(outbound.from_terminal)
                        and t.to_id == terminal_key(outbound.to_terminal)), None)
    ret_leg = None
    if inbound is not None:
        ret_leg = next((t for t in reversed(moves) if t.from_id == terminal_key(inbound.from_terminal)
                        and t.to_id == terminal_key(inbound.to_terminal)), None)
    card.update({
        "cost": {
            "transit": check.cost.transit,
            "admission": check.cost.admission,
            "total": check.cost.transit + check.cost.admission,  # 식비는 카드에 없다 (안건 6)
            "is_estimate": check.cost.is_estimate,
        },
        "duration_min": int((tl[-1].end_at - tl[0].start_at).total_seconds() // 60) if tl else 0,
        # 대전 시내 코스는 출발역 데이터가 없어 '대전 시내'로 둔다 (제안)
        "depart_terminal": outbound.from_terminal if outbound else f"{plan.region} 시내",
        "outbound_bus": None if out_leg is None else {
            "mode": out_leg.mode or outbound.mode,
            "from_terminal": outbound.from_terminal,
            "to_terminal": outbound.to_terminal,
            "depart_at": _iso(out_leg.start_at),
            "arrive_at": _iso(out_leg.end_at),
            "fare": outbound.fare or 0,
        },
        "return_time": _iso(ret_leg.start_at) if ret_leg is not None else None,
        "leave_last_place_by": _iso(check.leave_last_place_by),
        "return_alert_at": _iso(check.return_alert_at),
        "booking_recommended": False,  # 12/20 결정 대기 (점검표 2-3)
        "risk_flags": [],  # 12/20 결정 대기
        "transit_is_estimate": any(t.is_estimate for t in moves),
    })
    return card
