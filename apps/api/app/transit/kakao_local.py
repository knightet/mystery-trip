"""카카오 로컬 키워드 검색 어댑터 (대전 안 출발지 찾기, 12/22). 카카오 장소 검색은 이 파일에서만 한다.

공식 문서 (developers.kakao.com > 카카오맵 > REST API > 키워드로 장소 검색):
- GET https://dapi.kakao.com/v2/local/search/keyword.json, 헤더 Authorization: KakaoAK {REST API 키}
- 파라미터 query(검색어), size(1~15).
  응답 documents[].place_name·address_name·road_address_name·x(경도)·y(위도)
- 같은 REST 키를 쓴다 (scripts/ingest/kakao_ids.py와 같은 API).

저장·로그 (AGENTS.md 데이터 규칙·사용자 위치 저장 금지):
- 검색어(사용자가 적은 출발지)와 결과는 DB에도 메모리에도 두지 않고 로그에도 남기지 않는다.
  길 안내 한 번을 만드는 동안만 쓰고 버린다. 오류 로그에는 HTTP 상태와 카카오 code만 남긴다.
- 결과 중 이름·좌표만 읽는다. 주소는 대전 안인지 거르는 데만 쓰고 응답에 넣지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from app.transit.kakao_route import LIMIT_CODES, KakaoRouteError, KakaoRouteLimit, Point

SEARCH_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"
DAEJEON = "대전"  # 주소가 이 글자로 시작하는 결과만 쓴다 (출발지는 대전 고정)
SIZE = 15  # 카카오 최대. 대전 밖 같은 이름이 앞에 와도 대전 결과를 찾게


@dataclass(frozen=True)
class LocalHit:
    name: str
    point: Point  # (lat, lng)


def pick_daejeon(docs: list[dict]) -> LocalHit | None:
    """검색 결과 중 주소가 대전으로 시작하는 첫 곳. 없으면 None."""
    for d in docs:
        address = (d.get("road_address_name") or d.get("address_name") or "").strip()
        if not address.startswith(DAEJEON):
            continue
        try:
            return LocalHit(name=str(d["place_name"]), point=(float(d["y"]), float(d["x"])))
        except (KeyError, TypeError, ValueError):
            continue
    return None


class KakaoLocalClient:
    def __init__(self, api_key: str, timeout_sec: float, http: httpx.Client | None = None):
        if not api_key:
            raise ValueError("KAKAO_REST_API_KEY가 비어 있음")
        self._auth = {"Authorization": f"KakaoAK {api_key}"}
        self._http = http or httpx.Client(timeout=timeout_sec)

    def search(self, query: str) -> list[dict]:
        try:
            r = self._http.get(SEARCH_URL, params={"query": query, "size": SIZE}, headers=self._auth)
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
