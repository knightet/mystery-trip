"""ODsay 대중교통 어댑터 (B9-2). 실제 ODsay 호출은 이 파일에서만 한다 (external-api 스킬).

공식 문서 (lab.odsay.com > Document > API Reference, 12/21 확인):
- 대중교통 길찾기 v1.8: GET https://api.odsay.com/v1/api/searchPubTransPathT
  파라미터 apiKey, SX·SY(출발 경도·위도), EX·EY(도착 경도·위도), OPT(0 추천순), SearchType(0 도시내)
  응답 result.path[].info(totalTime 분, payment 원, mapObj) / subPath[](trafficType 1 지하철·2 버스·3 도보,
  sectionTime, distance, stationCount, lane[].busNo·name, intervalTime, startName, startX·startY, endX·endY,
  passStopList.stations[].x·y)
  오류 코드: -98 출·도착 700m 이내, -99 결과 없음, 3·4·5 정류장 없음, 6 서비스 지역 아님, -8·-9 입력 오류, 500
- 노선 그래픽 데이터: GET https://api.odsay.com/v1/api/loadLane?mapObject=0:0@{mapObj}
  응답 result.lane[](교통 구간 순서).section[].graphPos[].x·y
- 오류 응답 모양은 문서에 예시가 없어 {"error": {...}} 와 {"error": [{...}]} 둘 다 읽는다 (가정).

저장하지 않는다: 결과는 DB(travel_cache 포함)에 넣지 않는다 (B9-2, 약관 4.5.10).
캐시는 route.py의 메모리 캐시뿐.
내리는 정류장 이름(endName)은 읽지 않는다. 마지막 하차 정류장은 숨김 대상이라 처음부터 들고 있지 않는다.
재시도는 하지 않는다: 하루 30건(odsay_daily_cap)이라 실패하면 '경로 없음'으로 답한다.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import httpx

BASE = "https://api.odsay.com/v1/api"
# ODsay 키는 주소(apiKey=...)에 들어간다. httpx는 INFO로 요청 주소를 통째로 찍으므로 WARNING 위만 남긴다
# (키·좌표가 서버 로그에 남지 않게. 키 값은 로그에 쓰지 않는다 — AGENTS.md 비밀값).
logging.getLogger("httpx").setLevel(logging.WARNING)
Point = tuple[float, float]  # (lat, lng)

MODES = {1: "SUBWAY", 2: "BUS", 3: "WALK", 4: "TRAIN", 5: "BUS", 6: "BUS"}  # 4 열차, 5 고속, 6 시외
TOO_CLOSE = {"-98"}
NOT_FOUND = {"-99", "3", "4", "5", "6"}


class OdsayError(Exception):
    """ODsay 오류·시간 초과·모양이 다른 응답. 부른 쪽이 UPSTREAM_ERROR로 답한다."""


class OdsayNotFound(OdsayError):
    """경로가 없다 (NOT_FOUND)."""


class OdsayTooClose(OdsayError):
    """출·도착이 700m 이내 (-98). 부른 쪽이 도보 추정으로 답한다."""


@dataclass
class RawLeg:
    mode: str
    minutes: int
    distance_m: int
    line: str | None = None
    board_stop: str | None = None
    stops: int | None = None
    headway_min: int | None = None
    path: list[Point] = field(default_factory=list)


@dataclass
class RawRoute:
    total_minutes: int
    fare: int
    legs: list[RawLeg]
    map_obj: str | None = None


def _error(body: dict) -> None:
    err = body.get("error")
    if not err:
        return
    first = err[0] if isinstance(err, list) and err else err
    code = str(first.get("code", "")) if isinstance(first, dict) else ""
    if code in TOO_CLOSE:
        raise OdsayTooClose(code)
    if code in NOT_FOUND:
        raise OdsayNotFound(code)
    raise OdsayError(f"ODsay 오류 code={code or '?'}")


def _pt(x, y) -> Point | None:
    try:
        return (float(y), float(x))
    except (TypeError, ValueError):
        return None


def _lane_label(lane) -> str | None:
    lanes = lane if isinstance(lane, list) else [lane] if isinstance(lane, dict) else []
    names = []
    for ln in lanes:
        label = ln.get("busNo") or ln.get("name")
        if label and str(label) not in names:
            names.append(str(label))
    return "·".join(names) or None


def parse_path(body: dict, origin: Point, dest: Point) -> RawRoute:
    """첫 번째(추천) 경로. 도보 구간은 앞뒤 점을 잇고, 탈것 구간은 정류장 좌표를 잇는다.

    탈것 구간 경로선은 loadLane으로 덮어쓴다 (apply_lanes)."""
    _error(body)
    try:
        path = body["result"]["path"][0]
        info, subs = path["info"], path["subPath"]
    except (KeyError, IndexError, TypeError) as e:
        raise OdsayNotFound("path 없음") from e
    legs: list[RawLeg] = []
    for sp in subs:
        mode = MODES.get(int(sp.get("trafficType", 0)))
        if mode is None:
            raise OdsayError(f"모르는 trafficType {sp.get('trafficType')}")
        leg = RawLeg(mode=mode, minutes=int(sp.get("sectionTime") or 0),
                     distance_m=int(round(float(sp.get("distance") or 0))))
        if mode != "WALK":
            leg.line = _lane_label(sp.get("lane"))
            leg.board_stop = sp.get("startName")
            leg.stops = int(sp["stationCount"]) if sp.get("stationCount") is not None else None
            leg.headway_min = int(sp["intervalTime"]) if sp.get("intervalTime") else None
            stations = ((sp.get("passStopList") or {}).get("stations")) or []
            pts = [p for s in stations if (p := _pt(s.get("x"), s.get("y")))]
            if len(pts) < 2:
                ends = (_pt(sp.get("startX"), sp.get("startY")), _pt(sp.get("endX"), sp.get("endY")))
                pts = [p for p in ends if p]
            leg.path = pts
        legs.append(leg)
    # 도보 구간: 앞 구간 끝(없으면 출발점) → 뒤 구간 처음(없으면 도착점)
    for i, leg in enumerate(legs):
        if leg.mode == "WALK":
            before = next((lg.path[-1] for lg in reversed(legs[:i]) if lg.path), origin)
            after = next((lg.path[0] for lg in legs[i + 1:] if lg.path), dest)
            leg.path = [before, after]
    legs = [lg for lg in legs if not (lg.mode == "WALK" and lg.minutes == 0 and lg.distance_m == 0)]
    return RawRoute(total_minutes=int(info.get("totalTime") or sum(lg.minutes for lg in legs)),
                    fare=int(info.get("payment") or 0), legs=legs, map_obj=info.get("mapObj"))


def parse_lanes(body: dict) -> list[list[Point]]:
    """loadLane: 교통 구간 순서대로 경로선. 모양이 다르면 OdsayError."""
    _error(body)
    try:
        lanes = body["result"]["lane"]
    except (KeyError, TypeError) as e:
        raise OdsayError("lane 없음") from e
    out = []
    for lane in lanes:
        pts: list[Point] = []
        for sec in lane.get("section") or []:
            pts += [p for g in sec.get("graphPos") or [] if (p := _pt(g.get("x"), g.get("y")))]
        out.append(pts)
    return out


def apply_lanes(route: RawRoute, lanes: list[list[Point]]) -> None:
    """탈것 구간 수와 lane 수가 같을 때만 경로선을 바꾼다 (다르면 정류장 좌표 그대로)."""
    rides = [lg for lg in route.legs if lg.mode != "WALK"]
    if len(rides) != len(lanes):
        return
    for leg, pts in zip(rides, lanes, strict=True):
        if len(pts) >= 2:
            leg.path = pts


class OdsayClient:
    def __init__(self, api_key: str, timeout_sec: float, http: httpx.Client | None = None):
        if not api_key:
            raise ValueError("ODSAY_API_KEY가 비어 있음")
        self._key = api_key
        self._http = http or httpx.Client(timeout=timeout_sec)

    def _get(self, name: str, params: dict) -> dict:
        try:
            r = self._http.get(f"{BASE}/{name}", params={**params, "apiKey": self._key})
        except httpx.HTTPError as e:
            raise OdsayError(f"ODsay 연결 실패: {type(e).__name__}") from e  # 주소(키 포함)는 남기지 않는다
        if r.status_code != 200:
            raise OdsayError(f"ODsay HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError as e:
            raise OdsayError("ODsay 응답이 JSON이 아님") from e

    def search_path(self, origin: Point, dest: Point) -> RawRoute:
        body = self._get("searchPubTransPathT", {
            "SX": origin[1], "SY": origin[0], "EX": dest[1], "EY": dest[0], "OPT": 0, "SearchType": 0})
        return parse_path(body, origin, dest)

    def load_lane(self, map_obj: str) -> list[list[Point]]:
        return parse_lanes(self._get("loadLane", {"mapObject": f"0:0@{map_obj}"}))
