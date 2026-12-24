"""테스트 공통."""

import pytest

from app import config


@pytest.fixture(autouse=True)
def daejeon_courses(request, monkeypatch):
    """테스트용 장소 자료가 대전이라 테스트에서만 대전 코스를 켜 둔다.

    실제 설정은 인구감소지역 25곳에서만 코스를 만든다 (12/24). 이미 만든 대전 여행은 계속 열리므로
    대전 안 코스 처리도 계속 확인한다. 실제 설정을 보는 테스트는 `real_regions`를 붙인다.
    """
    if request.node.get_closest_marker("real_regions"):
        return
    real = config.enabled_regions
    monkeypatch.setattr(config, "enabled_regions", lambda: ["대전", *real()])
