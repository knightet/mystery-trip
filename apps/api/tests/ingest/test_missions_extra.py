"""missions_extra의 읽기·바꾸기 규칙 (DB·네트워크 없이)."""

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))

from scripts.ingest.missions_extra import EXTRA, find_existing, load_rows, parse_row  # noqa: E402

BASE = {"region": "대전", "name": "어느 장소", "accepted_answers": "", "answer_verified": "0",
        "source_url": "https://example.org/x", "checked_at": "2026-12-22", "replaces": "", "note": ""}


def test_committed_file_parses_and_quizzes_have_official_source():
    rows = load_rows(EXTRA)
    assert rows
    for r in rows:
        assert r["source_url"] and "ktriptips" not in r["source_url"]
        if r["mission_type"] == "퀴즈":
            assert r["answer_verified"] and r["accepted_answers"]


def test_committed_quiz_answer_not_in_place_name():
    # 도착하면 장소 이름이 공개되므로 정답이 이름 안에 있으면 퀴즈로 쓰지 않는다
    for r in load_rows(EXTRA):
        for a in r["accepted_answers"] or []:
            assert a.replace(" ", "") not in r["name"].replace(" ", "")


def test_answers_split_by_slash_and_verified_flag():
    r = parse_row({**BASE, "mission_type": "퀴즈", "prompt": "몇 호?",
                   "accepted_answers": "42호 관사/42호/42", "answer_verified": "1"})
    assert r["accepted_answers"] == ["42호 관사", "42호", "42"] and r["answer_verified"] is True


@pytest.mark.parametrize("row", [
    {"mission_type": "숙제", "prompt": "x"},
    {"mission_type": "찾기", "prompt": " "},
    {"mission_type": "퀴즈", "prompt": "x", "answer_verified": "1"},
    {"mission_type": "찾기", "prompt": "x", "accepted_answers": "a"},
    {"mission_type": "퀴즈", "prompt": "x", "accepted_answers": "a", "answer_verified": "1",
     "source_url": ""},
])
def test_bad_rows_rejected(row):
    with pytest.raises(ValueError):
        parse_row({**BASE, **row})


def test_find_existing_by_prefix_then_same_prompt():
    old = {"id": 1, "prompt": "철도관사촌에서 가장 유명하고 전시회가 ... [출처: 재게시]"}
    other = {"id": 2, "prompt": "다른 미션"}
    row = parse_row({**BASE, "mission_type": "퀴즈", "prompt": "철도관사촌에서 가장 유명하고 새 글?",
                     "accepted_answers": "42호", "answer_verified": "1",
                     "replaces": "철도관사촌에서 가장 유명하고"})
    assert find_existing([other, old], row) is old
    # 이미 바꾼 뒤 다시 돌리면 같은 글을 찾는다 (중복 없음)
    done = {"id": 1, "prompt": row["prompt"]}
    assert find_existing([other, done], row) is done
    new = parse_row({**BASE, "mission_type": "기록", "prompt": "새 기록"})
    assert find_existing([other, old], new) is None
