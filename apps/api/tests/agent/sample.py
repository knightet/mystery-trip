"""테스트·eval용 장소 JSON 읽기. 맨 바깥이 {trip_date, candidates:[...]} 모양이다."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from agent_io import Candidate
from pydantic import ValidationError


@dataclass
class Sample:
    trip_date: date
    candidates: list[Candidate]
    skipped: list[str] = field(default_factory=list)  # Candidate로 읽을 수 없어 뺀 장소 "이름: 문제 칸"


def load_sample(path: Path) -> Sample:
    """places_sample.json을 list[Candidate]로 읽는다.

    계약(Candidate)대로 읽고, 통과하지 못하는 장소(fee_adult·hidden_level·stay_min이 null 등)는
    값을 바꾸지 않고 뺀다. 뺀 장소와 문제 칸은 Sample.skipped에 남는다.
    """
    data = json.loads(path.read_text(encoding="utf-8"))
    sample = Sample(trip_date=date.fromisoformat(data["trip_date"]), candidates=[])
    for item in data["candidates"]:
        try:
            sample.candidates.append(Candidate.model_validate(item))
        except ValidationError as e:
            cols = ",".join(dict.fromkeys(str(err["loc"][0]) for err in e.errors()))
            sample.skipped.append(f"{item.get('name')}: {cols}")
    return sample
