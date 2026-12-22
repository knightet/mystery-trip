"""카카오 길찾기 어댑터 (B9-2). 실제 카카오 경로 호출은 이 파일에서만 한다 (external-api 스킬).

공식 문서 (developers.kakao.com > 카카오맵 > REST API, 12/21 확인):
- 대중교통 경로: GET https://dapi.kakao.com/v2/routing/publictraffic
  헤더 Authorization: KakaoAK {REST API 키}. 파라미터 start_x·start_y(출발 경도·위도), end_x·end_y(도착).
  응답 status(OK·STARTNODES_NULL·ENDNODES_NULL·EQUAL_POINTS·INVALID_REQUEST·NO_RESULTS),
  routes[].properties(totalTime 초, totalDistance m, fare.value 원),
  routes[].steps[].properties(type BUS·SUBWAY·WALKING, time 초, distance m, stops[].name, vehicles[].name),
  routes[].steps[].path.points [[경도, 위도], ...]
- 도보 경로: GET https://dapi.kakao.com/v2/routing/walk (같은 파라미터)
  응답 status(OK·SAME_POINT·START_LINK_NOT_FOUND·END_LINK_NOT_FOUND·TOO_MANY_SEARCH_LINK·TOO_FAR_AWAY·
  ROUTE_RESULT_NOT_FOUND), route.properties(totalTime, totalDistance), route.legs[].steps[].path.points
- 하루 무료 1,000건씩 (대중교통·도보 따로). 넘으면 HTTP 400 + code -10 (쿼터 문서·FAQ).
- 오류 코드: -10·-11 한도, -401 키, -3·-5 콘솔 설정·권한 (공통 오류 코드 표).

숨김·저장 (12/21 팀 요청):
- 서버에서만 부른다. s_name·e_name(출발·도착 이름)은 보내지 않는다 (카카오 기본값 '출발'·'도착').
- 마지막 하차 정류장 이름, 안내 문장(guidance), landingURL은 읽지 않는다. 처음부터 들고 있지 않는다.
- 결과는 DB에도 메모리에도 두지 않는다 (요청마다 새로 부른다).
- 좌표는 카카오 [경도, 위도]를 여기서 (위도, 경도)로 바꾼다. 계약 path는 [lat, lng].
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field

import httpx

BASE = "https://dapi.kakao.com/v2/routing"
# httpx는 INFO로 요청 주소(좌표 포함)를 찍으므로 WARNING 위만 남긴다 (좌표·키가 서버 로그에 남지 않게).
logging.getLogger("httpx").setLevel(logging.WARNING)
Point = tuple[float, float]  # (lat, lng)

MODES = {"BUS": "BUS", "SUBWAY": "SUBWAY", "WALKING": "WALK"}
TOO_CLOSE = {"EQUAL_POINTS", "SAME_POINT"}
NOT_FOUND = {"NO_RESULTS", "STARTNODES_NULL", "ENDNODES_NULL", "START_LINK_NOT_FOUND", "END_LINK_NOT_FOUND",
             "ROUTE_RESULT_NOT_FOUND", "TOO_FAR_AWAY"}
LIMIT_CODES = {-10, -11}
LINE_SEP = "·"  # 같은 구간을 가는 버스가 여럿일 때 번호 사이


class KakaoRouteError(Exception):
    """카카오 오류·시간 초과·모양이 다른 응답. 부른 쪽이 UPSTREAM_ERROR로 답한다."""


class KakaoRouteNotFound(KakaoRouteError):
    """경로가 없다 (NOT_FOUND)."""


class KakaoRouteTooClose(KakaoRouteError):
    """출발과 도착이 같다. 부른 쪽이 도보로 답한다."""


class KakaoRouteLimit(KakaoRouteError):
    """카카오 쪽 하루·한 달 한도 (LIMIT)."""


@dataclass
class RawLeg:
    mode: str
    minutes: int
    distance_m: int
    line: str | None = None
    board_stop: str | None = None
    stops: int | None = None
    headway_min: int | None = None  # 카카오는 배차 간격을 주지 않는다
    path: list[Point] = field(default_factory=list)
    # 직선거리로 그린 도보 구간 (카카오 대중교통 경로에 도보 선이 없을 때). 서버가 도보 경로로 바꾼다
    estimated: bool = False


@dataclass
class RawRoute:
    total_minutes: int
    fare: int
    legs: list[RawLeg]


def _minutes(sec) -> int:
    return math.ceil(float(sec or 0) / 60)


def _points(step: dict) -> list[Point]:
    out: list[Point] = []
    for p in ((step.get("path") or {}).get("points")) or []:
        try:
            out.append((float(p[1]), float(p[0])))  # [경도, 위도] → (위도, 경도)
        except (TypeError, ValueError, IndexError):
            continue
    return out


def _status(body: dict) -> None:
    status = body.get("status")
    if status == "OK":
        return
    if status in TOO_CLOSE:
        raise KakaoRouteTooClose(status)
    if status in NOT_FOUND:
        raise KakaoRouteNotFound(status)
    raise KakaoRouteError(f"카카오 status={status or '?'}")


def parse_transit(body: dict) -> RawRoute:
    """첫 번째(추천) 경로. 탈것 구간의 타는 정류장만 읽고 내리는 정류장은 읽지 않는다."""
    _status(body)
    try:
        route = body["routes"][0]
        props, steps = route["properties"], route["steps"]
    except (KeyError, IndexError, TypeError) as e:
        raise KakaoRouteNotFound("routes 없음") from e
    legs: list[RawLeg] = []
    for st in steps:
        sp = st.get("properties") or {}
        mode = MODES.get(sp.get("type"))
        if mode is None:
            raise KakaoRouteError(f"모르는 구간 type {sp.get('type')}")
        leg = RawLeg(mode=mode, minutes=_minutes(sp.get("time")), distance_m=int(sp.get("distance") or 0),
                     path=_points(st))
        if mode != "WALK":
            names = []
            for v in sp.get("vehicles") or []:
                name = (v or {}).get("name")
                if name and str(name) not in names:
                    names.append(str(name))
            stops = sp.get("stops") or []
            leg.line = LINE_SEP.join(names) or None
            leg.board_stop = (stops[0] or {}).get("name") if stops else None
            leg.stops = max(len(stops) - 1, 0) if stops else None
        legs.append(leg)
    fare = (props.get("fare") or {}).get("value")
    return RawRoute(total_minutes=_minutes(props.get("totalTime")), fare=int(fare or 0), legs=legs)


def parse_walk(body: dict) -> RawRoute:
    """도보 경로 한 구간 (안내 문장·landingUrl은 읽지 않는다)."""
    _status(body)
    try:
        route = body["route"]
        props = route["properties"]
        pts = [p for leg in route["legs"] for st in leg["steps"] for p in _points(st)]
    except (KeyError, TypeError) as e:
        raise KakaoRouteNotFound("route 없음") from e
    minutes = _minutes(props.get("totalTime"))
    leg = RawLeg(mode="WALK", minutes=minutes, distance_m=int(props.get("totalDistance") or 0), path=pts)
    return RawRoute(total_minutes=minutes, fare=0, legs=[leg])


class KakaoRouteClient:
    def __init__(self, api_key: str, timeout_sec: float, http: httpx.Client | None = None):
        if not api_key:
            raise ValueError("KAKAO_REST_API_KEY가 비어 있음")
        self._auth = {"Authorization": f"KakaoAK {api_key}"}
        self._http = http or httpx.Client(timeout=timeout_sec)

    def _get(self, kind: str, origin: Point, dest: Point) -> dict:
        params = {"start_x": origin[1], "start_y": origin[0], "end_x": dest[1], "end_y": dest[0]}
        try:
            r = self._http.get(f"{BASE}/{kind}", params=params, headers=self._auth)
        except httpx.HTTPError as e:
            raise KakaoRouteError(f"카카오 연결 실패: {type(e).__name__}") from e  # 키·좌표는 남기지 않는다
        try:
            body = r.json()
        except ValueError as e:
            raise KakaoRouteError(f"카카오 HTTP {r.status_code}, JSON 아님") from e
        if r.status_code != 200:
            code = body.get("code") if isinstance(body, dict) else None
            if code in LIMIT_CODES:
                raise KakaoRouteLimit(f"카카오 한도 code={code}")
            raise KakaoRouteError(f"카카오 HTTP {r.status_code} code={code}")
        return body

    def transit(self, origin: Point, dest: Point) -> RawRoute:
        return parse_transit(self._get("publictraffic", origin, dest))

    def walk(self, origin: Point, dest: Point) -> RawRoute:
        return parse_walk(self._get("walk", origin, dest))
