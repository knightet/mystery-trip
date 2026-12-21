"""PgPlaceRepo가 DB 행을 Place로 묶는지 (가짜 연결, 실제 DB 없이).

실제 SQL은 scripts/db_setup.py + scripts/smoke_db.py로 확인한다 (pytest와 따로).
"""

from datetime import date, time

from app.repo import PgPlaceRepo


class FakeConn:
    def __init__(self, tables):
        self.tables = tables
        self.queries = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self.queries.append((sql, params))
        table = next(t for t in ("place_hours", "closure_rules", "place_missions", "holidays", "places")
                     if f"from {t}" in sql)
        rows = self.tables[table]
        return type("R", (), {"fetchall": lambda _s: rows})()


def test_pg_repo_groups_children():
    tables = {
        "places": [{"id": "p1", "name": "가짜", "region": "대전", "categories": ["역사·유산"],
                    "status": "검증완료", "hidden_level": 2, "indoor": True, "local_shop": False,
                    "stay_min": 60, "fee_adult": 0, "lat": 36.3, "lng": 127.4, "open_all_year": False}],
        "place_hours": [{"place_id": "p1", "season": "동절기", "months": [11, 12, 1, 2], "weekdays": None,
                         "includes_holidays": False, "always_open": False, "open_time": time(9),
                         "close_time": time(18), "last_entry": None, "last_entry_offset_min": 30,
                         "area": None}],
        "closure_rules": [{"place_id": "p1", "rule_type": "weekday", "weekday": 1, "shift_if_holiday": True}],
        "place_missions": [{"place_id": "p1", "mission_type": "퀴즈", "prompt": "?",
                            "accepted_answers": ["a"], "answer_verified": True}],
        "holidays": [{"date": date(2026, 12, 25), "name": "성탄절", "holiday_key": "christmas"}],
    }
    conn = FakeConn(tables)
    repo = PgPlaceRepo(connect=lambda: conn)
    [p] = repo.places(region="대전")
    assert p.hours[0].months == (11, 12, 1, 2) and p.hours[0].last_entry_offset_min == 30
    assert p.closures[0].shift_if_holiday is True
    assert p.missions[0].accepted_answers == ("a",)
    assert "status = '검증완료'" in conn.queries[0][0] and conn.queries[0][1] == ["대전"]
    assert repo.holidays()[0].holiday_key == "christmas"
