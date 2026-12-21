"""TMAP 대중교통 어댑터. 실제 TMAP 호출은 이 파일에서만 한다 (external-api 스킬).

공식 문서 (SK open API > TMAP 대중교통 > 경로 > 대중교통, 12/21 확인):
- POST https://apis.openapi.sk.com/transit/routes, 헤더 appKey·Accept: application/json
- 본문: startX/startY/endX/endY(경도·위도 문자열, WGS84), searchDttm(yyyymmddhhmi, 타임머신)
- 응답: metaData.plan.itineraries[].totalTime(초)·totalDistance(m)·fare.regular.totalFare·legs[].mode
  (WALK, BUS, SUBWAY, EXPRESS BUS, TRAIN, AIRPLANE, FERRY)
- 경로 없음: HTTP 200 + {"result": {"status": 11~14, "message": ...}}
재시도는 하지 않는다: 한 번 더 부르면 하루 10건(tmap_daily_cap)을 쓰고, 실패하면 거리 추정이 대신한다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime

import httpx

from app.clock import KST

URL = "https://apis.openapi.sk.com/transit/routes"
TIMEOUT_SEC = 10  # 네트워크 대기 (규칙 숫자 아님)
WALK_ONLY, TRANSIT = "도보", "대중교통"  # travel_cache mode check 값과 같다


class TmapError(Exception):
    """TMAP에서 쓸 만한 경로를 받지 못했다. 부른 쪽이 거리 추정으로 바꾼다."""


@dataclass(frozen=True)
class TmapRoute:
    mode: str  # '도보' / '대중교통'
    minutes: int
    distance_m: int
    fare: int


def parse_routes(body: dict) -> TmapRoute:
    """응답에서 가장 빠른 경로 하나. 경로가 없거나 모양이 다르면 TmapError."""
    result = body.get("result")
    if result is not None:
        raise TmapError(f"TMAP 경로 없음 status={result.get('status')}")
    try:
        itineraries = body["metaData"]["plan"]["itineraries"]
    except (KeyError, TypeError) as e:
        raise TmapError("TMAP 응답에 itineraries가 없음") from e
    if not itineraries:
        raise TmapError("TMAP 경로 0개")
    best = min(itineraries, key=lambda it: it["totalTime"])
    modes = {leg.get("mode") for leg in best.get("legs", [])}
    fare = ((best.get("fare") or {}).get("regular") or {}).get("totalFare") or 0
    return TmapRoute(
        mode=WALK_ONLY if modes <= {"WALK"} else TRANSIT,
        minutes=math.ceil(best["totalTime"] / 60),
        distance_m=int(best.get("totalDistance") or 0),
        fare=int(fare),
    )


class TmapClient:
    def __init__(self, app_key: str, http: httpx.Client | None = None):
        if not app_key:
            raise ValueError("TMAP_APP_KEY가 비어 있음")
        self._key = app_key
        self._http = http or httpx.Client(timeout=TIMEOUT_SEC)

    def route(self, a: tuple[float, float], b: tuple[float, float], depart_at: datetime) -> TmapRoute:
        body = {
            "startX": str(a[1]),
            "startY": str(a[0]),
            "endX": str(b[1]),
            "endY": str(b[0]),
            "format": "json",
            "searchDttm": depart_at.astimezone(KST).strftime("%Y%m%d%H%M"),
        }
        headers = {"appKey": self._key, "Accept": "application/json", "Content-Type": "application/json"}
        try:
            r = self._http.post(URL, json=body, headers=headers)
        except httpx.HTTPError as e:
            raise TmapError(f"TMAP 연결 실패: {type(e).__name__}") from e
        if r.status_code != 200:
            raise TmapError(f"TMAP HTTP {r.status_code}")
        try:
            data = r.json()
        except ValueError as e:
            raise TmapError("TMAP 응답이 JSON이 아님") from e
        return parse_routes(data)
