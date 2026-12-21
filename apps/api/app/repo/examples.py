"""예시 코스 (example_courses). B7이 3회 실패 때 대체 코스로 쓴다. fallback_ready=true인 것만 읽는다."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class ExampleCourse:
    code: str
    title: str
    region: str
    stops: tuple[dict, ...]  # ({seq, place_id, stay_min}, ...) — schema_draft 7


class ExampleRepo(Protocol):
    def ready(self, region: str) -> list[ExampleCourse]: ...


def example_from(r: dict) -> ExampleCourse:
    stops = r["stops"] if not isinstance(r["stops"], str) else json.loads(r["stops"])
    return ExampleCourse(
        code=r["code"], title=r["title"], region=r["region"],
        stops=tuple(sorted(stops, key=lambda s: s["seq"])),
    )


@dataclass
class FakeExampleRepo:
    courses: list[ExampleCourse] = field(default_factory=list)

    def ready(self, region: str) -> list[ExampleCourse]:
        return [c for c in self.courses if c.region == region]


class PgExampleRepo:
    def __init__(self, connect=None):
        from app.db import connect as default_connect

        self._connect = connect or default_connect

    def ready(self, region: str) -> list[ExampleCourse]:
        with self._connect() as conn:
            rows = conn.execute(
                "select code, title, region, stops from example_courses "
                "where region = %s and fallback_ready order by code",
                [region],
            ).fetchall()
        return [example_from(r) for r in rows]
