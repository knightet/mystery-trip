"""list_candidates (B7 1차): 요청 → 지역 고르기 → 그날 여는 검증완료 장소 → agent_io.Candidate 목록.

소영 님(A) 파이프라인은 이 함수(또는 tools로 감싼 것)만 부른다. 결과 모양은 packages/contracts/agent_io.
점수(score)는 1차 제안이다. 일행 유형 가중치(spec.md 3-6)는 규칙이 정해지면 rules.json에 넣고 바꾼다.
"""

from __future__ import annotations

import os
import random
from dataclasses import dataclass, field

from agent_io import Candidate, GenerateRequest, OpenWindow

from app import config
from app.opening import HolidayCalendar, day_status
from app.repo.places import Place, PlaceRepo

FOOD = "맛집·카페"


class NoRegionAvailable(Exception):
    """켤 수 있는 지역이 없다 (검증완료·맛집 수가 rules.json 기준 미만)."""


@dataclass
class CandidateResult:
    region: str
    candidates: list[Candidate]
    excluded: list[dict] = field(default_factory=list)  # {place_id, name, reason} — 로그·디버그용


def region_ready(places: list[Place], rules: dict) -> bool:
    food = [p for p in places if FOOD in p.categories]
    return len(places) >= rules["region_min_verified"] and len(food) >= rules["region_min_food"]


def region_order(repo: PlaceRepo, seed: int | None, rules: dict) -> list[str]:
    """코스를 찾아볼 지역 순서. DEMO_REGION이 있으면 그 지역 하나뿐.
    없으면 켜진 지역 중 seed로 하나를 먼저(choose_region과 같은 지역), 나머지는 seed로 섞어 뒤에 둔다.
    첫 지역에서 코스 3개가 안 나오면 서버가 다음 지역을 이어서 해 본다."""
    demo = os.getenv("DEMO_REGION", "").strip()
    regions = config.enabled_regions()
    if demo:
        if demo not in regions:
            raise NoRegionAvailable(f"DEMO_REGION={demo}은(는) config/regions.json에 없다")
        return [demo]
    ready = sorted(r for r in regions if region_ready(repo.places(region=r), rules))
    if not ready:
        raise NoRegionAvailable(
            f"검증완료 {rules['region_min_verified']}곳·맛집 {rules['region_min_food']}곳 "
            "기준을 넘는 지역이 없다")
    rng = random.Random(seed)
    first = rng.choice(ready)
    rest = [r for r in ready if r != first]
    rng.shuffle(rest)
    return [first, *rest]


def choose_region(repo: PlaceRepo, seed: int | None, rules: dict) -> str:
    """기본안(decisions.md '지역 고르기'): DEMO_REGION이 있으면 그 지역, 아니면 켜진 지역 중 seed로 하나."""
    return region_order(repo, seed, rules)[0]


def score(place: Place) -> float:
    """1차 제안: 기본 1.0, 덜 알려진 곳(2·3) +0.5, 로컬 가게 +0.2, 휴무 모름 -0.3."""
    s = 1.0
    if (place.hidden_level or 1) >= 2:
        s += 0.5
    if place.local_shop:
        s += 0.2
    if place.open_all_year is None:
        s -= 0.3
    return round(s, 2)


def admission_fee(place: Place) -> int | None:
    """이용료(입장료). 맛집·카페는 입장료가 없어 빈칸을 0으로 본다 (안건 6 기본안: 예산 = 대중교통 + 이용료).
    그 밖의 장소는 빈칸이면 모름(None) → 후보에서 뺀다 (contract_draft 4-1 제안)."""
    if place.fee_adult is None and FOOD in place.categories:
        return 0
    return place.fee_adult


def list_candidates(request: GenerateRequest, repo: PlaceRepo, region: str | None = None) -> CandidateResult:
    rules = config.rules()
    region = region or choose_region(repo, request.seed, rules)
    cal = HolidayCalendar(repo.holidays())
    out, excluded = [], []
    for p in repo.places(region=region, verified_only=True):
        why = None
        if p.lat is None or p.lng is None:
            why = "좌표 없음"
        elif p.stay_min is None:
            why = "머무는 시간 모름"
        elif admission_fee(p) is None:
            why = "이용료 모름"
        elif admission_fee(p) > request.budget_per_person:
            why = "이용료가 1인 예산보다 큼"
        status = day_status(p, request.trip_date, cal, rules)
        if why is None and not status.is_open:
            why = status.message_ko
        if why:
            excluded.append({"place_id": p.id, "name": p.name, "reason": why})
            continue
        out.append(Candidate(
            place_id=p.id, name=p.name, region=p.region, categories=list(p.categories),
            hidden_level=p.hidden_level or 1, indoor=p.indoor, local_shop=p.local_shop,
            stay_min=p.stay_min, fee_adult=admission_fee(p), lat=p.lat, lng=p.lng,
            open_windows=[OpenWindow(open_at=w.open_at, close_at=w.close_at, last_entry_at=w.last_entry_at)
                          for w in status.windows],
            always_open=status.always_open, score=score(p), tag_material=p.tag_material,
        ))
    out.sort(key=lambda c: (-c.score, c.name))
    return CandidateResult(region=region, candidates=out, excluded=excluded)
