"""저장소(PlaceRepo)에서 ValidationData를 채운다. B7 build_tools가 요청마다 한 번 부른다."""

from __future__ import annotations

from datetime import time

from agent_io import GenerateRequest

from app import config
from app.repo.places import PlaceRepo, TransitRoute
from app.validator.engine import TravelFn, ValidationData

OUT, IN = "가는 편", "오는 편"


def pick_route(routes: list[TransitRoute], direction: str) -> TransitRoute | None:
    """방향이 같은 노선이 여럿이면 막차가 늦은 쪽(없으면 첫 행). 세종 BRT B1·B2처럼 여럿일 수 있다."""
    same = [r for r in routes if r.direction == direction]
    if not same:
        return None
    return max(same, key=lambda r: (r.last_departure_next_day, r.last_departure or time.min))


def load_validation_data(
    repo: PlaceRepo,
    request: GenerateRequest,
    region: str,
    travel: TravelFn,
    candidate_ids: set[str] | None = None,
) -> ValidationData:
    routes = repo.transit_routes(region)
    # 다른 지역·확인필요 장소도 읽어 두어야 실패 이유를 정확히 쓴다 (v0 장소 100여 곳)
    places = {p.id: p for p in repo.places(verified_only=False)}
    return ValidationData(
        request=request,
        region=region,
        places=places,
        holidays=repo.holidays(),
        travel=travel,
        rules=config.rules(),
        outbound=pick_route(routes, OUT),
        inbound=pick_route(routes, IN),
        candidate_ids=candidate_ids,
    )
