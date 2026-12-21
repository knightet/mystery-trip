"""docs/sample_strings.md의 예시 20개가 기대 결과대로 나뉘는지 본다 (B3 완료 확인).

문서를 그대로 읽어 테스트로 쓴다. 문서를 고치면 테스트도 같이 바뀐다.
"""

import json
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))

from scripts.ingest.hours_parser import HOUR_DEFAULTS, RULE_DEFAULTS, parse_place  # noqa: E402

DOC = REPO / "docs" / "sample_strings.md"


def load_examples():
    text = DOC.read_text(encoding="utf-8")
    blocks = re.split(r"\n### (\d+)\. ", text)[1:]
    out = []
    for num, body in zip(blocks[0::2], blocks[1::2], strict=True):
        title = body.splitlines()[0]

        def field(label, body=body):
            m = re.search(rf"- {label}: (.+)", body)
            line = m.group(1).strip()
            return None if line.startswith("(빈칸)") else line

        hours = field("동절기 운영시간")
        last = field("입장 마감")
        off_line = field("휴무")
        hours = re.findall(r"`([^`]*)`", hours)[0] if hours else None
        last = re.findall(r"`([^`]*)`", last)[0] if last else None
        off = re.findall(r"`([^`]*)`", off_line) if off_line else []
        result = re.search(r"- 결과: (.+)", body).group(1)
        expected = json.loads(re.search(r"```json\n(.*?)\n```", body, re.S).group(1))
        out.append(pytest.param(hours, last, off, result, expected, id=f"{num}-{title}"))
    return out


def norm_hours(rows):
    return sorted(json.dumps({**HOUR_DEFAULTS, **r}, ensure_ascii=False, sort_keys=True) for r in rows)


def norm_rules(rows):
    return sorted(json.dumps({**RULE_DEFAULTS, **r}, ensure_ascii=False, sort_keys=True) for r in rows)


def test_doc_has_20_examples():
    assert len(load_examples()) == 20


@pytest.mark.parametrize("hours,last,off,result,expected", load_examples())
def test_sample_string(hours, last, off, result, expected):
    res = parse_place(hours, last, off)
    assert res.open_all_year == expected["open_all_year"]
    assert norm_hours(res.place_hours) == norm_hours(expected["place_hours"])
    assert norm_rules(res.closure_rules) == norm_rules(expected["closure_rules"])
    if "parse_failures로 보냄" in result:
        assert res.failed
    elif "부분 파싱" in result:
        assert res.partial, res.issues
    else:
        assert not res.failed and not res.issues, res.issues


def test_blank_closure_is_unknown_not_open_all_year():
    res = parse_place("10:00~18:00", None, [])
    assert res.open_all_year is None
    assert res.closure_rules == []


def test_always_open():
    """12/21 팀 결정: 상시 개방 = 언제나 엶."""
    res = parse_place("상시 개방", None, [])
    assert res.place_hours[0]["always_open"] is True
    assert res.open_all_year is True
    assert not res.failed and not res.issues


def test_always_open_with_shop_note_is_partial():
    res = parse_place("상시 개방, 연중무휴 (골목 안 카페·전시공간은 가게별 상이)", None, [])
    assert [r["always_open"] for r in res.place_hours] == [True]
    assert res.open_all_year is True and res.closure_rules == []
    assert res.partial


def test_always_open_ignores_area_closure_field():
    res = parse_place("마을 산책은 상시. 체험관은 주말 10:00~17:00", None, ["월", "화"])
    assert [r["always_open"] for r in res.place_hours] == [True]
    assert res.closure_rules == []


def test_maeil_is_not_an_area():
    res = parse_place("매일 11:00~21:00", None, [])
    assert [(r["area"], r["weekdays"], r["open_time"], r["close_time"]) for r in res.place_hours] == [
        (None, None, "11:00", "21:00")]


def test_open_all_year_inside_parens_is_ignored():
    text = "11:00~21:00, 명절 연휴 휴무 (관광공사는 연중무휴 → 보수적으로 명절 휴무로 봄)"
    res = parse_place(text, None, ["명절·신정"])
    assert res.open_all_year is False
    assert any(r["rule_type"] == "named_holiday" for r in res.closure_rules)


@pytest.mark.parametrize("text", [
    "11:30~21:30, 준비시간 14:50~17:00 (토요일은 없음), 매주 일요일 휴무",
    "11:30~21:30 (브레이크 14:50~17:00)",
    "11:30~21:30, 브레이크타임 14:50~17:00",
])
def test_break_words_split_rows(text):
    res = parse_place(text, None, [])
    assert sorted((r["area"], r["open_time"], r["close_time"]) for r in res.place_hours) == [
        (None, "11:30", "14:50"), (None, "17:00", "21:30")]
