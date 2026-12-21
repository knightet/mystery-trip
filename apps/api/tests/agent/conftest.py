import json
from datetime import datetime
from pathlib import Path

import pytest
from agent_io import Candidate, GenerateRequest

from tests.agent.sample import load_sample


@pytest.fixture(autouse=True)
def _token_cap(monkeypatch):
    """출력 토큰 상한은 필수라(비면 config 오류) 테스트마다 값을 넣는다."""
    monkeypatch.setenv("LLM_MAX_OUTPUT_TOKENS", "1000")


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


def plans_json(candidates: list[Candidate], region: str, counts: int, plans: int = 3) -> str:
    """가짜 LLM 답: 후보를 돌려 가며 장소 counts곳짜리 코스 plans개."""
    out = []
    for k in range(plans):
        picks = [candidates[(k + i) % len(candidates)] for i in range(counts)]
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
        out.append(
            {
                "region": region,
                "title": f"조합 {start}-{k}",
                "focus": ["역사·유산"],
                "stops": [{"place_id": c.place_id, "stay_min": 60} for c in picks],
            }
        )
    return out


def answer(plans: list[dict]) -> str:
    return json.dumps({"plans": plans}, ensure_ascii=False)
