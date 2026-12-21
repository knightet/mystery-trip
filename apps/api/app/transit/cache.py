"""travel_cache: TMAP 결과(24시간 미만)와 팀 측정값만 (AGENTS.md 데이터 규칙). 카카오는 넣지 않는다.

TMAP 하루 호출 수도 여기서 센다: 오늘(KST) 받아 저장한 TMAP 행 수.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from typing import Protocol

TMAP = "tmap"


@dataclass(frozen=True)
class CachedLeg:
    provider: str
    from_key: str
    to_key: str
    mode: str
    minutes: int
    fare: int | None
    distance_m: int | None
    fetched_at: datetime
    expires_at: datetime | None


class TravelCache(Protocol):
    def get(self, from_key: str, to_key: str, now: datetime) -> CachedLeg | None: ...
    def put(self, leg: CachedLeg) -> None: ...
    def count_since(self, provider: str, since: datetime) -> int: ...


def _alive(c: CachedLeg, now: datetime) -> bool:
    return c.expires_at is None or c.expires_at > now


def _pick(rows: list[CachedLeg]) -> CachedLeg | None:
    # 팀 측정값이 있으면 그것, 아니면 가장 최근 TMAP
    rows = sorted(rows, key=lambda c: (c.provider == "team", c.fetched_at), reverse=True)
    return rows[0] if rows else None


class MemoryTravelCache:
    """테스트·DB 없는 실행용."""

    def __init__(self, rows: list[CachedLeg] | None = None):
        self.rows: dict[tuple[str, str, str, str], CachedLeg] = {}
        for r in rows or []:
            self.put(r)

    def get(self, from_key, to_key, now):
        return _pick(
            [c for c in self.rows.values() if (c.from_key, c.to_key) == (from_key, to_key) and _alive(c, now)]
        )

    def put(self, leg):
        self.rows[(leg.provider, leg.from_key, leg.to_key, leg.mode)] = replace(leg)

    def count_since(self, provider, since):
        return sum(1 for c in self.rows.values() if c.provider == provider and c.fetched_at >= since)


class PgTravelCache:
    """Supabase travel_cache 테이블. unique (provider, from_key, to_key, mode)."""

    def __init__(self, connect=None):
        if connect is None:
            from app.db import connect
        self._connect = connect

    def get(self, from_key, to_key, now):
        with self._connect() as conn:
            rows = conn.execute(
                "select provider, from_key, to_key, mode, minutes, fare, distance_m, fetched_at, expires_at "
                "from travel_cache where from_key = %s and to_key = %s "
                "and (expires_at is null or expires_at > %s)",
                [from_key, to_key, now],
            ).fetchall()
        return _pick([CachedLeg(**r) for r in rows])

    def put(self, leg):
        with self._connect() as conn:
            # 만료된 TMAP 행은 읽지도 남기지도 않는다 (schema_draft 11)
            conn.execute(
                "delete from travel_cache where provider = %s and expires_at <= %s", [TMAP, leg.fetched_at]
            )
            conn.execute(
                "insert into travel_cache (provider, from_key, to_key, mode, minutes, fare, distance_m, "
                "fetched_at, expires_at) values (%s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "on conflict (provider, from_key, to_key, mode) do update set minutes = excluded.minutes, "
                "fare = excluded.fare, distance_m = excluded.distance_m, fetched_at = excluded.fetched_at, "
                "expires_at = excluded.expires_at",
                [
                    leg.provider,
                    leg.from_key,
                    leg.to_key,
                    leg.mode,
                    leg.minutes,
                    leg.fare,
                    leg.distance_m,
                    leg.fetched_at,
                    leg.expires_at,
                ],
            )

    def count_since(self, provider, since):
        with self._connect() as conn:
            row = conn.execute(
                "select count(*) as n from travel_cache where provider = %s and fetched_at >= %s",
                [provider, since],
            ).fetchone()
        return int(row["n"])
