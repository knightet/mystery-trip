"""현재 시각은 now_kst() 하나로만 얻는다.

서버(Render)는 UTC라서 datetime.now()를 그대로 쓰면 요일·막차가 9시간 틀린다.
DEMO_DATE(YYYY-MM-DD)가 있으면 날짜만 그 날로 바꾸고 시각은 지금 시각을 쓴다.
"""

import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")


def demo_date() -> date | None:
    raw = os.getenv("DEMO_DATE", "").strip()
    if not raw:
        return None
    return date.fromisoformat(raw)


def now_kst() -> datetime:
    now = datetime.now(KST)
    fixed = demo_date()
    if fixed is not None:
        now = now.replace(year=fixed.year, month=fixed.month, day=fixed.day)
    return now


def today_kst() -> date:
    return now_kst().date()
