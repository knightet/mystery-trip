"""카카오 길찾기 실제 키 확인 (B9-2). CI·평소 pytest에서는 키가 없어 건너뛴다.

    $env:KAKAO_REST_API_KEY 가 있을 때: .venv\\Scripts\\python -m pytest apps/api -q -m live
한 번 돌리면 카카오 대중교통 1건(하루 1,000건 중)을 쓴다.
"""

import os

import pytest

from app import config
from app.transit.kakao_route import KakaoRouteClient
from app.transit.route import RouteService

pytestmark = pytest.mark.live


@pytest.mark.skipif(not os.getenv("KAKAO_REST_API_KEY"), reason="KAKAO_REST_API_KEY 없음 (live)")
def test_kakao_route_daejeon():
    key = os.environ["KAKAO_REST_API_KEY"]
    svc = RouteService(KakaoRouteClient(key, config.rules()["route_timeout_sec"]))
    r = svc.find((36.366868, 127.387019), (36.327685, 127.427224))  # 둔산 → 원도심 (약 5km)
    assert r.reason != "UPSTREAM_ERROR", "카카오맵 사용 설정·REST 키를 확인하세요"
    assert r.available and r.provider == "KAKAO" and all(len(lg.path) >= 2 for lg in r.legs)
    lat, lng = r.legs[1].path[0]
    assert 36 < lat < 37 and 127 < lng < 128  # [위도, 경도]로 바뀌었는지
