"""list_candidates (B7 1차): 요청 → 지역 고르기 → 그날 여는 검증완료 장소 → agent_io.Candidate 목록.

소영 님(A) 파이프라인은 이 함수(또는 tools로 감싼 것)만 부른다. 결과 모양은 packages/contracts/agent_io.
점수(score)는 1차 제안이다. 일행 유형 가중치(spec.md 3-6)는 규칙이 정해지면 rules.json에 넣고 바꾼다.
"""

from __future__ import annotations

import logging
import os
import random
import re
from dataclasses import dataclass, field
from datetime import timedelta

from agent_io import Candidate, GenerateRequest, OpenWindow

from app import config
from app.opening import HolidayCalendar, day_status
from app.repo.places import Place, PlaceRepo
from app.validator.engine import night_only, sunset_at

FOOD = "맛집·카페"
log = logging.getLogger(__name__)


class NoRegionAvailable(Exception):
    """켤 수 있는 지역이 없다 (검증완료·맛집 수가 rules.json 기준 미만)."""


@dataclass
class CandidateResult:
    region: str
    candidates: list[Candidate]
    excluded: list[dict] = field(default_factory=list)  # {place_id, name, reason} — 로그·디버그용


def usable(place: Place) -> bool:
    """좌표·머무는 시간이 있는 장소. 없으면 list_candidates가 늘 빼므로 지역 기준 수에도 세지 않는다."""
    return place.lat is not None and place.lng is not None and place.stay_min is not None


def region_ready(places: list[Place], rules: dict) -> bool:
    """좌표·머무는 시간이 있는 검증완료 장소 수와 그중 맛집·카페 수가 rules.json 기준 이상."""
    places = [p for p in places if usable(p)]
    food = [p for p in places if FOOD in p.categories]
    return len(places) >= rules["region_min_verified"] and len(food) >= rules["region_min_food"]


def demo_regions() -> list[str]:
    """DEMO_REGION 값 → 지역 목록. '대전' 하나 또는 '대전,부여,공주'처럼 여럿.

    쉼표·가운뎃점·띄어쓰기로 나눈다.
    """
    raw = os.getenv("DEMO_REGION", "")
    out: list[str] = []
    for name in re.split(r"[,·\s]+", raw.strip()):
        if name and name not in out:
            out.append(name)
    return out


def ready_regions(repo: PlaceRepo, rules: dict) -> list[str]:
    """지금 코스를 만들 지역 (가나다순, DEMO_REGION이 있으면 그 지역(들) 안에서 적은 순서).

    데이터가 모자란 지역(region_ready 미달)은 뺀다. DEMO_REGION 지역도 마찬가지로 빼되,
    DEMO_REGION 지역이 모두 모자라면 데모를 위해 그대로 쓴다 (로그에 경고).
    DEMO_REGION은 데모 녹화 때만 넣고 평소에는 비워 둔다 (docs/deploy.md). 걸려 있으면 매번 로그에 남긴다.
    """
    regions = config.enabled_regions()
    demo = demo_regions()
    if demo:
        unknown = [r for r in demo if r not in regions]
        if unknown:
            raise NoRegionAvailable(f"DEMO_REGION={','.join(unknown)}은(는) config/regions.json에 없다")
        ready = [r for r in demo if region_ready(repo.places(region=r), rules)]
        if not ready:
            log.warning("DEMO_REGION=%s 지역 모두 데이터 기준 미달 — 데모라서 그대로 쓴다", ",".join(demo))
            ready = demo
        elif len(ready) < len(demo):
            log.warning("DEMO_REGION 중 데이터 기준 미달이라 뺀 지역: %s",
                        ",".join(r for r in demo if r not in ready))
        log.info("DEMO_REGION=%s — 이 지역 안에서만 고른다 (평소에는 비워 둔다)", ",".join(demo))
        return ready
    return sorted(r for r in regions if region_ready(repo.places(region=r), rules))


def region_order(repo: PlaceRepo, seed: int | None, rules: dict) -> list[str]:
    """코스를 찾아볼 지역 순서 (ready_regions 안에서).
    seed로 하나를 먼저(choose_region과 같은 지역), 나머지는 seed로 섞어 뒤에 둔다.
    모자 3개에 지역을 나눠 주는 것은 card_regions, 모자라면 뒤 지역으로 바꿔 해 보는 것은 generate가 한다."""
    ready = ready_regions(repo, rules)
    if not ready:
        raise NoRegionAvailable(
            f"검증완료 {rules['region_min_verified']}곳·맛집 {rules['region_min_food']}곳 "
            "기준을 넘는 지역이 없다")
    rng = random.Random(seed)
    first = rng.choice(ready)
    rest = [r for r in ready if r != first]
    rng.shuffle(rest)
    return [first, *rest]


# 모자 지역: 모두 같음 / 2개 같고 1개 다름 / 모두 다름
SAME, ONE_OFF, ALL_DIFF = "SAME", "ONE_OFF", "ALL_DIFF"


def card_regions(regions: list[str], seed: int | None, count: int = 3) -> tuple[str, list[str]]:
    """모자 count개의 지역 (12/22 이태희 요청, decisions.md '지역 고르기' 기본안 변경 — 3명 합의 대기).

    세 경우 중 하나를 seed로 같은 확률로 고른다: 모두 같음 / 2개 같고 1개 다름 / 모두 다름.
    지역이 모자라면 될 수 있는 경우 안에서만 고른다 (1곳이면 모두 같음, 2곳이면 모두 다름은 빠짐).
    regions는 region_order 결과(앞 지역부터 쓴다). 모자 순서는 seed로 섞어 다른 지역이 늘 끝에 오지 않게 한다.
    """
    if not regions:
        raise NoRegionAvailable("지역 없음")
    patterns = [SAME]
    if len(regions) >= 2:
        patterns.append(ONE_OFF)
    if len(regions) >= count:
        patterns.append(ALL_DIFF)
    rng = random.Random(f"card_regions:{seed}")
    pattern = rng.choice(patterns)
    if pattern == SAME:
        slots = [regions[0]] * count
    elif pattern == ONE_OFF:
        slots = [regions[0]] * (count - 1) + [regions[1]]
    else:
        slots = list(regions[:count])
    rng.shuffle(slots)
    return pattern, slots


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


def night_unreachable(place: Place, request: GenerateRequest, rules: dict) -> bool:
    """해 진 뒤에만 가는 곳(야경)인데 이 일정으로는 해 진 뒤에 닿기 어렵다 → 후보에서 뺀다.

    AI는 야경 장소를 코스 마지막에 두지만, 아침에 출발하면 마지막 장소도 일몰 전이라 검증(HOURS)에서
    늘 떨어지고 다시 고르기만 되풀이한다 (12/22 배포 서버에서 확인). 앞 장소들에 가장 오래 머물러도
    일몰 전이거나, 해 진 뒤 머물면 귀가 시각을 넘으면 뺀다. 이동 시간은 세지 않는다(뺄 때 더 엄하게).
    """
    if not night_only(place):
        return False
    row = next(r for r in config.load("intensity.json")["intensities"] if r["code"] == request.intensity)
    sunset = sunset_at(request.trip_date, rules)
    last_arrival = request.depart_after + timedelta(minutes=(row["place_count"] - 1) * row["stay_min_high"])
    return last_arrival < sunset or sunset + timedelta(minutes=place.stay_min or 0) > request.return_by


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
        elif night_unreachable(p, request, rules):
            why = "해 진 뒤에만 가는 곳인데 일정이 일몰 전에 끝남"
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
