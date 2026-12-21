import json

import pytest

from app.agent.prompt import (
    CANDIDATE_FIELDS,
    NO_FEW_SHOT,
    candidates_json,
    load_templates,
    party_type,
    render_prompts,
)
from app.config import enabled_regions, load, rules
from tests.agent.conftest import SAMPLE


def test_sample_loads_as_candidates(sample):
    raw = json.loads(SAMPLE.read_text(encoding="utf-8"))
    assert sample.trip_date.isoformat() == raw["trip_date"]
    assert len(sample.candidates) + len(sample.skipped) == len(raw["candidates"])
    assert sample.skipped == []  # DB(list_candidates)가 만든 샘플은 계약에 다 맞는다
    assert {c.region for c in sample.candidates} == set(enabled_regions())
    assert all(c.fee_adult is not None for c in sample.candidates)


@pytest.mark.parametrize(
    ("male", "female", "expected"),
    [
        (1, 0, "혼자"),
        (0, 1, "혼자"),
        (1, 1, "데이트"),
        (2, 0, "친구"),
        (0, 3, "친구"),
        (2, 1, "혼성 그룹"),
        (2, 2, "혼성 그룹"),
    ],
)
def test_party_type(male, female, expected):
    assert party_type(male, female) == expected


def test_templates_have_two_sections_without_memo():
    system, user = load_templates()
    assert system.startswith("너는")
    assert "메모" not in system and "메모" not in user
    assert not user.startswith("```") and not user.endswith("```")


def test_system_has_course_planner_skill_rules():
    system, _ = load_templates()
    needles = ["place_id", "지역 1곳", "맛집·카페", "hidden_level", "indoor", "title"]
    needles += ["장소 이름", "가중치", "단정"]
    for needle in needles:
        assert needle in system


def test_render_fills_known_values(request_normal, region_candidates):
    p = render_prompts(request_normal, region_candidates, "공주")
    rows = load("intensity.json")["intensities"]
    place_count = next(r["place_count"] for r in rows if r["code"] == "NORMAL")
    assert p.place_count == place_count
    assert f"코스당 {place_count}곳" in p.user
    assert "보통" in p.system
    assert "남 1명, 여 1명 (데이트)" in p.user
    weekday = "월화수목금토일"[request_normal.trip_date.weekday()]
    assert f"{request_normal.trip_date.isoformat()} ({weekday}요일)" in p.user
    assert "출발: 대전 09:00, 귀가 기준 시각: 21:00" in p.user
    assert str(rules()["max_overlap_ratio"]) in p.system
    assert "Mystery Trip" in p.system
    assert NO_FEW_SHOT in p.system


def test_unknown_rules_stay_as_placeholders(request_normal, region_candidates):
    p = render_prompts(request_normal, region_candidates, "공주")
    assert p.unresolved == [
        "lunch_end",
        "lunch_start",
        "meal_count_min",
        "plan_count",
        "stay_min_high",
        "stay_min_low",
        "sunset_time",
    ]
    assert "{{plan_count}}" in p.system


def test_extra_values_fill_placeholders(request_normal, region_candidates):
    p = render_prompts(request_normal, region_candidates, "공주", extra={"plan_count": "3"})
    assert "plan_count" not in p.unresolved


def test_candidates_json_has_only_allowed_fields(region_candidates):
    rows = json.loads(candidates_json(region_candidates))
    assert len(rows) == len(region_candidates)
    for row in rows:
        assert set(row) == CANDIDATE_FIELDS


