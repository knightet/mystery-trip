import json
from datetime import datetime
from pathlib import Path

import pytest
from agent_io import Candidate, GenerateRequest

from app.agent.planner import food_category
from tests.agent.sample import load_sample


@pytest.fixture(autouse=True)
def _token_cap(monkeypatch):
    """출력 토큰 상한은 필수라(비면 config 오류) 테스트마다 값을 넣는다."""
    monkeypatch.setenv("LLM_MAX_OUTPUT_TOKENS", "1000")


@pytest.fixture
def no_quick_fix(monkeypatch):
    """LLM이 다시 고르는 흐름을 보는 테스트용: 코드가 한 곳 바꿔 살리는 단계를 끈다."""
    monkeypatch.setattr("app.agent.pipeline.quick_fix", lambda *args, **kwargs: None)


@pytest.fixture(autouse=True)
def _no_real_llm_key(monkeypatch):
    """.env에 키가 있어도 테스트가 실제 OpenAI를 부르지 않게 비운다 (필요한 테스트는 직접 넣는다)."""
    monkeypatch.setenv("LLM_API_KEY", "")


SAMPLE = Path(__file__).parent / "fixtures" / "places_sample.json"


@pytest.fixture(scope="session")
def sample():
    return load_sample(SAMPLE)


@pytest.fixture
def region_candidates(sample) -> list[Candidate]:
    return [c for c in sample.candidates if c.region == "공주"]


@pytest.fixture
def request_normal(sample) -> GenerateRequest:
    trip_date = sample.trip_date
    return GenerateRequest(
        male_count=1,
        female_count=1,
        budget_per_person=30000,
        trip_date=trip_date,
        depart_after=datetime.fromisoformat(f"{trip_date}T09:00:00+09:00"),
        return_by=datetime.fromisoformat(f"{trip_date}T21:00:00+09:00"),
        intensity="NORMAL",
        reveal_mode="FULL",
        seed=1,
    )


def _with_meal(picks: list[Candidate], candidates: list[Candidate]) -> list[Candidate]:
    """식사 개수 검사를 통과하게: 맛집·카페가 없으면 마지막 장소를 맛집·카페 후보로 바꾼다."""
    food_name = food_category()
    # 뒤쪽 후보부터 쓴다 (앞쪽은 테스트가 휴무로 잡는다)
    food = [c for c in reversed(candidates) if food_name in c.categories]
    if any(food_name in c.categories for c in picks):
        return picks
    taken = {c.place_id for c in picks}
    spare = [c for c in food if c.place_id not in taken] or food
    return [*picks[:-1], spare[0]]


def plans_json(candidates: list[Candidate], region: str, counts: int, plans: int = 3) -> str:
    """가짜 LLM 답: 후보를 돌려 가며 장소 counts곳짜리 코스 plans개."""
    out = []
    for k in range(plans):
        picks = _with_meal([candidates[(k + i) % len(candidates)] for i in range(counts)], candidates)
        out.append(
            {
                "region": region,
                "title": f"테스트 코스 {k}",
                "focus": ["역사·유산"],
                "stops": [{"place_id": c.place_id, "stay_min": 60} for c in picks],
            }
        )
    return json.dumps({"plans": out}, ensure_ascii=False)


@pytest.fixture
def request_monday(request_normal) -> GenerateRequest:
    """같은 조건, 날짜만 월요일(2026-12-28)."""
    d = "2026-12-28"
    return request_normal.model_copy(
        update={
            "trip_date": datetime.fromisoformat(d).date(),
            "depart_after": datetime.fromisoformat(f"{d}T09:00:00+09:00"),
            "return_by": datetime.fromisoformat(f"{d}T21:00:00+09:00"),
        }
    )


def disjoint_plans(
    candidates: list[Candidate], region: str, counts: int, plans: int = 3, start: int = 0
) -> list[dict]:
    """장소가 겹치지 않는 코스 plans개(후보를 순서대로 잘라 씀)."""
    out = []
    for k in range(plans):
        picks = [candidates[(start + k * counts + i) % len(candidates)] for i in range(counts)]
        picks = _with_meal(picks, candidates)
        out.append(
            {
                "region": region,
                "title": f"조합 {start}-{k}",
                "focus": ["역사·유산"],
                "stops": [{"place_id": c.place_id, "stay_min": 60} for c in picks],
            }
        )
    return out


def plan_calls(client) -> list[dict]:
    """가짜 LLM 호출 중 코스 조합·다시 고르기만 (카드 글 호출은 뺀다)."""
    return [c for c in client.calls if c["json_schema"].get("title") != "CardTextOutput"]


def answer(plans: list[dict]) -> str:
    return json.dumps({"plans": plans}, ensure_ascii=False)


def replan_answer(plan: dict, changes: list[str] | None = None) -> str:
    """가짜 LLM의 다시 고르기 답 (course_replan.v1 출력 형식)."""
    return json.dumps({"plan": plan, "changes": changes or []}, ensure_ascii=False)


def pytest_collection_modifyitems(config, items):
    """@pytest.mark.live 테스트는 `-m live`로 따로 고를 때만 돈다 (기본 pytest·CI에서는 뺀다)."""
    if "live" in (config.getoption("-m") or ""):
        return
    kept = [i for i in items if "live" not in i.keywords]
    if len(kept) != len(items):
        config.hook.pytest_deselected(items=[i for i in items if "live" in i.keywords])
        items[:] = kept
