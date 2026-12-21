import time
from datetime import date

import pytest

from app import clock


@pytest.fixture
def utc_server(monkeypatch):
    """Render처럼 서버 시간대가 UTC여도 결과가 같아야 한다."""
    if not hasattr(time, "tzset"):
        pytest.skip("Windows에는 time.tzset이 없어 TZ 바꾸기 테스트를 건너뜀")
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.delenv("TZ")
    time.tzset()


def test_now_kst_is_seoul(monkeypatch):
    monkeypatch.delenv("DEMO_DATE", raising=False)
    now = clock.now_kst()
    assert now.utcoffset().total_seconds() == 9 * 3600


def test_demo_date_overrides_date_only(monkeypatch):
    monkeypatch.setenv("DEMO_DATE", "2026-12-28")
    now = clock.now_kst()
    assert now.date() == date(2026, 12, 28)
    assert now.utcoffset().total_seconds() == 9 * 3600
    assert clock.today_kst() == date(2026, 12, 28)


def test_same_result_on_utc_server(monkeypatch, utc_server):
    monkeypatch.setenv("DEMO_DATE", "2026-12-28")
    assert clock.today_kst() == date(2026, 12, 28)
    assert clock.now_kst().utcoffset().total_seconds() == 9 * 3600


def test_kst_independent_of_local_tz(monkeypatch):
    """로컬 시간대와 상관없이 KST 오프셋이 붙는다 (Windows에서도 도는 판)."""
    monkeypatch.delenv("DEMO_DATE", raising=False)
    from datetime import datetime, timezone

    utc_now = datetime.now(timezone.utc)
    kst_now = clock.now_kst()
    assert abs((kst_now - utc_now).total_seconds()) < 5
