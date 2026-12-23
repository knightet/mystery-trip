"""저장소(PlaceRepo)에서 ValidationData를 채운다. B7 build_tools가 요청마다 한 번 부른다."""

from __future__ import annotations

from agent_io import GenerateRequest

from app import config
from app.repo.places import PlaceRepo
from app.validator.engine import TravelFn, ValidationData
from app.validator.pick import IN, OUT, pick_route
from app.validator.rides import base_terminal, plan_rides

__all__ = ["IN", "OUT", "load_validation_data", "pick_route"]


def load_validation_data(
    repo: PlaceRepo,
    request: GenerateRequest,
    region: str,
    travel: TravelFn,
    candidate_ids: set[str] | None = None,
) -> ValidationData:
    rides = plan_rides(repo.transit_routes, request.start_region, region, request.end_region,
                       repo.direct_routes)
    # 다른 지역·확인필요 장소도 읽어 두어야 실패 이유를 정확히 쓴다 (v0 장소 100여 곳)
    places = {p.id: p for p in repo.places(verified_only=False)}
    return ValidationData(
        request=request,
        region=region,
        places=places,
        holidays=repo.holidays(),
        travel=travel,
        rules=config.rules(),
        first=rides.first,
        outbound=rides.outbound,
        inbound=rides.inbound,
        last=rides.last,
        start_terminal=(base_terminal(repo.transit_routes, region)
                        if rides.outbound is None and region == request.start_region
                        and request.start_point is None else None),
        end_terminal=(base_terminal(repo.transit_routes, region)
                      if rides.inbound is None and region == request.end_region
                      and request.end_point is None else None),
        candidate_ids=candidate_ids,
    )
