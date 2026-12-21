"""ODsay 실제 키 확인 (B9-2). CI·평소 pytest에서는 키가 없어 건너뛴다.

    $env:ODSAY_API_KEY 가 있을 때: .venv\\Scripts\\python -m pytest apps/api -q -m live
한 번 돌리면 ODsay 2건(하루 30건 중)을 쓴다.
"""

import os

import pytest

from app import config
from app.transit.odsay import OdsayClient
from app.transit.route import RouteService

pytestmark = pytest.mark.live


@pytest.mark.skipif(not os.getenv("ODSAY_API_KEY"), reason="ODSAY_API_KEY 없음 (live)")
def test_odsay_route_daejeon():
    svc = RouteService(OdsayClient(os.environ["ODSAY_API_KEY"], config.rules()["route_timeout_sec"]))
    r = svc.find((36.3310, 127.4380), (36.3277, 127.4272))  # 대전역 동쪽 → 원도심 (약 1km)
    assert r.reason != "UPSTREAM_ERROR", "키·IP 등록을 확인하세요"
    assert r.available and r.legs and all(len(lg.path) >= 2 for lg in r.legs)
