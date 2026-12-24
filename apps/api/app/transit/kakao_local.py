"""카카오 로컬 어댑터 (출발·도착 위치 찾기, 12/22). 카카오 장소·주소 검색은 이 파일에서만 한다.

공식 문서 (developers.kakao.com > 카카오맵 > REST API):
- 키워드로 장소 검색: GET https://dapi.kakao.com/v2/local/search/keyword.json
  파라미터 query(검색어), size(1~15).
  응답 documents[].place_name·address_name·road_address_name·x(경도)·y(위도)
- 주소로 좌표 바꾸기: GET .../v2/local/search/address.json (query). 응답 documents[].address_name·x·y
- 좌표로 행정구역 바꾸기: GET .../v2/local/geo/coord2regioncode.json (x, y).
  응답 documents[].region_type(B 법정동·H 행정동)·address_name
- 헤더 Authorization: KakaoAK {REST API 키}. 같은 REST 키를 쓴다 (scripts/ingest/kakao_ids.py와 같은 API).

저장·로그 (AGENTS.md 데이터 규칙·사용자 위치 저장 금지):
- 검색어(사용자가 적은 곳)·좌표와 결과는 DB에도 메모리에도 두지 않고 로그에도 남기지 않는다.
  요청 한 번에 답하는 동안만 쓰고 버린다. 오류 로그에는 HTTP 상태와 카카오 code만 남긴다.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from app.transit.kakao_route import LIMIT_CODES, KakaoRouteError, KakaoRouteLimit, Point

BASE = "https://dapi.kakao.com/v2/local"
SIZE = 15  # 카카오 최대. 다른 지역의 같은 이름이 앞에 와도 고른 지역 결과를 찾게
CITIES = ("서울", "인천", "대전", "세종", "부산", "대구", "광주")  # 도 이름 없이 주소가 시작하는 곳
PROVINCES = ("경기", "강원", "충남", "충청남도", "충북", "충청북도", "전북", "전라북도",
             "전남", "전라남도", "경북", "경상북도", "경남", "경상남도")  # 나머지 지역이 있는 도


@dataclass(frozen=True)
class LocalHit:
    name: str
    point: Point  # (lat, lng)
    address: str = ""


def region_of(address: str, regions: list[str]) -> str | None:
    """주소가 속한 지역 이름 (config/regions.json name_ko). 우리가 다루지 않는 곳이면 None.
    '충남 공주시 …' → 공주. 동·면 이름만 같은 곳(예 충남 부여군 금산리)은 세지 않는다."""
    words = address.split()
    if not words:
        return None
    for city in CITIES:
        if words[0].startswith(city):
            return city if city in regions else None
    if len(words) < 2 or not words[0].startswith(PROVINCES):
        return None
    # 경기 광주시는 광주광역시가 아니다
    return next((r for r in regions if r not in CITIES and words[1] in (f"{r}시", f"{r}군")), None)


def by_ship(address: str) -> bool:
    """배나 비행기를 타야 나올 수 있는 곳. 가까운 역을 알려 줘도 쓸 수 없다."""
    return address.startswith("제주") or "울릉군" in address


def read_hits(docs: list[dict]) -> list[LocalHit]:
    """검색 결과에서 이름·주소·좌표만. 모양이 다른 줄은 뺀다."""
    out = []
    for d in docs:
        address = (d.get("road_address_name") or d.get("address_name") or "").strip()
        try:
            out.append(LocalHit(name=str(d.get("place_name") or address),
                                point=(float(d["y"]), float(d["x"])), address=address))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def pick_in(docs: list[dict], region: str) -> LocalHit | None:
    """검색 결과 중 그 지역 안의 첫 곳. 없으면 None."""
    return next((h for h in read_hits(docs) if region_of(h.address, [region]) == region), None)


class KakaoLocalClient:
    def __init__(self, api_key: str, timeout_sec: float, http: httpx.Client | None = None):
        if not api_key:
            raise ValueError("KAKAO_REST_API_KEY가 비어 있음")
        self._auth = {"Authorization": f"KakaoAK {api_key}"}
        self._http = http or httpx.Client(timeout=timeout_sec)

    def search(self, query: str) -> list[dict]:
        """장소 이름으로 찾기. 없으면 주소로 한 번 더."""
        docs = self._get("search/keyword.json", {"query": query, "size": SIZE})
        return docs or self._get("search/address.json", {"query": query, "size": SIZE})

    def address_at(self, point: Point) -> str | None:
        """그 좌표의 동네 주소 (예 '대전광역시 유성구 궁동'). 우리나라 밖이면 None."""
        docs = self._get("geo/coord2regioncode.json", {"x": point[1], "y": point[0]})
        docs = sorted(docs, key=lambda d: d.get("region_type") != "B")  # 법정동 먼저
        return next((str(d["address_name"]) for d in docs if d.get("address_name")), None)

    def _get(self, path: str, params: dict) -> list[dict]:
        try:
            r = self._http.get(f"{BASE}/{path}", params=params, headers=self._auth)
        except httpx.HTTPError as e:
            # 검색어는 오류 문구에도 남기지 않는다
            raise KakaoRouteError(f"카카오 검색 연결 실패: {type(e).__name__}") from e
        try:
            body = r.json()
        except ValueError as e:
            raise KakaoRouteError(f"카카오 검색 HTTP {r.status_code}, JSON 아님") from e
        if r.status_code != 200:
            code = body.get("code") if isinstance(body, dict) else None
            if code in LIMIT_CODES:
                raise KakaoRouteLimit(f"카카오 검색 한도 code={code}")
            raise KakaoRouteError(f"카카오 검색 HTTP {r.status_code} code={code}")
        docs = body.get("documents") if isinstance(body, dict) else None
        if not isinstance(docs, list):
            raise KakaoRouteError("카카오 검색 응답 모양이 다름")
        return docs
