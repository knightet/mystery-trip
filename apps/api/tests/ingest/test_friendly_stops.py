"""하차 정류장 팀 메모 빼기 (scripts/ingest/friendly_stops.py). DB 없음."""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))

from scripts.ingest import demo_check as dc  # noqa: E402
from scripts.ingest import friendly_stops as fs  # noqa: E402


def test_new_text_has_no_team_memo():
    for key, (old, new) in fs.FIXES.items():
        assert old != new, key
        assert set(dc.stop_issues(new)) <= {"택시 권장"}, (key, new)  # 택시 권장은 사용자에게 필요한 안내
        assert "http" not in new and "043-" not in new, key


def test_taxi_advice_is_kept():
    for key, (old, new) in fs.FIXES.items():
        assert ("택시" in old) == ("택시" in new), key


def test_plan_change_moves_old_text_to_note_once():
    old, new = fs.FIXES[("부여", "백제기와문화관")]
    stop, note = fs.plan_change("부여", "백제기와문화관", old, "TourAPI 좌표")
    assert stop == new
    assert note == f"TourAPI 좌표; {fs.NOTE_PREFIX}{old}"
    assert fs.plan_change("부여", "백제기와문화관", new, note) is None  # 다시 돌려도 그대로


def test_skips_when_db_text_changed_or_unknown_place():
    assert fs.plan_change("부여", "백제기와문화관", "누가 먼저 고친 글", None) is None
    assert fs.plan_change("대전", "없는 곳", "확인 필요", None) is None
