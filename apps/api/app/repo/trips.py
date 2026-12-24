"""여행 저장소 (B9). trips·trip_steps 테이블 (db/migrations/0001_init.sql)과 generations 읽기.

pytest는 MemoryTripRepo만 쓴다 (네트워크·실제 DB 없이). 사용자 위치·사진 칸은 없다.
단계에는 화면에 낼 장소 칸(이름·카테고리·좌표·하차 정류장·카카오 링크)을 같이 읽어 둔다.
무엇을 응답에 낼지는 app.services.trips.serialize_public_step 한 곳에서만 정한다.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol

from app.repo.place_names import english_name
from app.repo.place_photos import place_photo


class ShareCodeTaken(Exception):
    """share_code가 이미 있다 (만들 때 다른 코드로 다시)."""


@dataclass
class StepRecord:
    seq: int
    place_id: str
    status: str  # LOCKED / OPEN / ARRIVED / DONE / SKIPPED
    planned_arrive_at: datetime | None
    planned_leave_at: datetime | None
    tags: list[str]
    # [{mission_id, type, prompt, skippable, accepted_answers?}] — accepted_answers는 서버만 본다
    missions: list[dict]
    # 장소 칸 (places에서 읽음, 저장하지 않음)
    name: str
    category: str
    lat: float | None
    lng: float | None
    alight_stop: str | None
    kakao_place_url: str | None
    mission_result: str | None = None
    stamp: bool = False
    arrive_method: str | None = None
    opened_at: datetime | None = None
    arrived_at: datetime | None = None
    completed_at: datetime | None = None
    name_en: str | None = None  # data/place_names_en.csv
    photo_url: str | None = None  # data/place_photos.csv


@dataclass
class TripRecord:
    share_code: str
    generation_id: str
    plan_index: int
    reveal_mode: str
    trip_date: date
    male_count: int
    female_count: int
    region: str
    status: str  # READY / IN_PROGRESS / FINISHED
    current_seq: int
    leave_last_place_by: datetime
    return_alert_at: datetime
    steps: list[StepRecord] = field(default_factory=list)
    finished_at: datetime | None = None
    lang: str = "ko"  # 코스를 만들 때 고른 언어 (generations.request)
    id: str | None = None
    # 고른 출발·도착 지역 (generations.request). 지역 이름만 있고 고른 위치의 좌표는 어디에도 남기지 않는다
    start_region: str = "대전"
    end_region: str = "대전"
    # 대화로 일정 바꾸기 (0007_trip_chat.sql). 대화 글은 어디에도 남기지 않는다
    chat_count: int = 0
    change_count: int = 0
    pending_change: dict | None = None  # 확인을 기다리는 제안 하나
    current_check: dict | None = None  # {check, budget}: 바꾼 뒤 남은 일정의 검증 결과와 남은 교통비 예산

    def step(self, seq: int) -> StepRecord | None:
        return next((s for s in self.steps if s.seq == seq), None)

    @property
    def stamps(self) -> int:
        return sum(1 for s in self.steps if s.stamp)


class TripRepo(Protocol):
    def generation(self, generation_id: str) -> dict | None: ...
    def insert(self, trip: TripRecord) -> None: ...
    def load(self, share_code: str) -> TripRecord | None: ...
    def update(self, trip: TripRecord) -> None: ...

    def count_chat(self, trip: TripRecord, limit: int) -> bool:
        """말한 횟수를 1 올린다. 이미 limit이면 False. 동시에 여러 번 와도 limit을 넘지 않는다."""

    def save_pending(self, trip: TripRecord, pending: dict) -> None: ...

    def replace_rest(self, trip: TripRecord, *, change_id: str, ahead: list[StepRecord],
                     steps: list[StepRecord], current_check: dict, leave_last_place_by: datetime,
                     return_alert_at: datetime) -> bool:
        """안 간 단계(ahead)를 steps로 바꾼다. 그사이 제안이 바뀌었거나 도착했으면 아무것도 안 하고 False."""


# ---------------------------------------------------------------- 메모리 (테스트·DB 없는 개발)
class MemoryTripRepo:
    """generations는 MemoryGenerationStore (rows: {id: row}). 같은 프로세스에서 만든 코스만 보인다."""

    def __init__(self, generations: Any):
        self._generations = generations
        self.trips: dict[str, TripRecord] = {}
        self._lock = threading.Lock()

    def generation(self, generation_id):
        return self._generations.rows.get(str(generation_id))

    def insert(self, trip):
        if trip.share_code in self.trips:
            raise ShareCodeTaken(trip.share_code)
        trip.id = str(uuid.uuid4())
        self.trips[trip.share_code] = trip

    def load(self, share_code):
        return self.trips.get(share_code)

    def update(self, trip):
        self.trips[trip.share_code] = trip

    def count_chat(self, trip, limit):
        with self._lock:
            now = self.trips[trip.share_code]
            if now.chat_count >= limit:
                return False
            now.chat_count += 1
            return True

    def save_pending(self, trip, pending):
        self.trips[trip.share_code].pending_change = pending

    def replace_rest(self, trip, *, change_id, ahead, steps, current_check, leave_last_place_by,
                     return_alert_at):
        with self._lock:
            now = self.trips[trip.share_code]
            waiting = [s for s in now.steps if s.status in ("OPEN", "LOCKED")]
            if ((now.pending_change or {}).get("change_id") != change_id
                    or [s.seq for s in waiting] != [s.seq for s in ahead]):
                return False
            now.steps = [s for s in now.steps if s.status not in ("OPEN", "LOCKED")] + list(steps)
            now.change_count += 1
            now.pending_change, now.current_check = None, current_check
            now.leave_last_place_by, now.return_alert_at = leave_last_place_by, return_alert_at
            return True


# ---------------------------------------------------------------- 실제 DB
def _f(v) -> float | None:
    return float(v) if v is not None else None


class PgTripRepo:
    """Supabase. 부를 때마다 짧게 연결한다."""

    TRIP_COLS = ("share_code", "generation_id", "plan_index", "reveal_mode", "trip_date", "male_count",
                 "female_count", "status", "current_seq", "leave_last_place_by", "return_alert_at")
    STEP_STATE = ("status", "planned_arrive_at", "planned_leave_at", "mission_result", "stamp",
                  "arrive_method", "opened_at", "arrived_at", "completed_at")

    def __init__(self, connect=None):
        from app.db import connect as default_connect

        self._connect = connect or default_connect

    def generation(self, generation_id):
        with self._connect() as conn:
            return conn.execute(
                "select id, request, region, plans, checks, error_code from generations where id = %s",
                [str(generation_id)]).fetchone()

    def insert(self, trip):
        import psycopg

        vals = [getattr(trip, c) for c in self.TRIP_COLS]
        with self._connect() as conn:
            try:
                got = conn.execute(
                    f"insert into trips ({', '.join(self.TRIP_COLS)}) "
                    f"values ({', '.join(['%s'] * len(self.TRIP_COLS))}) returning id", vals).fetchone()
            except psycopg.errors.UniqueViolation as e:
                conn.rollback()
                raise ShareCodeTaken(trip.share_code) from e
            trip.id = str(got["id"])
            self._insert_steps(conn, trip.id, trip.steps)
            conn.commit()

    @staticmethod
    def _insert_steps(conn, trip_id: str, steps: list[StepRecord]) -> None:
        from psycopg.types.json import Jsonb

        with conn.cursor() as cur:
            cur.executemany(
                "insert into trip_steps (trip_id, seq, place_id, status, planned_arrive_at,"
                " planned_leave_at, tags, missions, opened_at)"
                " values (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [(trip_id, s.seq, s.place_id, s.status, s.planned_arrive_at, s.planned_leave_at, s.tags,
                  Jsonb(s.missions), s.opened_at) for s in steps])

    def load(self, share_code):
        with self._connect() as conn:
            t = conn.execute(
                # 지역은 고른 모자(plans[plan_index])의 지역. 모자마다 지역이 다를 수 있다 (12/22)
                "select t.*, coalesce(g.plans -> t.plan_index ->> 'region', g.region) as region,"
                " coalesce(g.request ->> 'lang', 'ko') as lang,"
                " coalesce(g.request ->> 'start_region', '대전') as start_region,"
                " coalesce(g.request ->> 'end_region', '대전') as end_region"
                " from trips t join generations g on g.id = t.generation_id"
                " where t.share_code = %s", [share_code]).fetchone()
            if t is None:
                return None
            rows = conn.execute(
                "select s.*, p.name, p.region as place_region, p.categories, p.lat, p.lng,"
                " p.nearest_stop, p.kakao_place_url"
                " from trip_steps s join places p on p.id = s.place_id where s.trip_id = %s order by s.seq",
                [t["id"]]).fetchall()
        steps = [StepRecord(
            seq=r["seq"], place_id=str(r["place_id"]), status=r["status"],
            planned_arrive_at=r["planned_arrive_at"], planned_leave_at=r["planned_leave_at"],
            tags=list(r["tags"] or []), missions=list(r["missions"] or []), name=r["name"],
            category=r["categories"][0], lat=_f(r["lat"]), lng=_f(r["lng"]), alight_stop=r["nearest_stop"],
            kakao_place_url=r["kakao_place_url"], mission_result=r["mission_result"], stamp=r["stamp"],
            arrive_method=r["arrive_method"], opened_at=r["opened_at"], arrived_at=r["arrived_at"],
            completed_at=r["completed_at"], name_en=english_name(r["place_region"], r["name"]),
            photo_url=place_photo(r["place_region"], r["name"])) for r in rows]
        return TripRecord(
            id=str(t["id"]), share_code=t["share_code"], generation_id=str(t["generation_id"]),
            plan_index=t["plan_index"], reveal_mode=t["reveal_mode"], trip_date=t["trip_date"],
            male_count=t["male_count"], female_count=t["female_count"], region=t["region"],
            status=t["status"], current_seq=t["current_seq"], leave_last_place_by=t["leave_last_place_by"],
            return_alert_at=t["return_alert_at"], finished_at=t["finished_at"], steps=steps,
            lang=t["lang"], start_region=t["start_region"], end_region=t["end_region"],
            # 0007을 아직 적용하지 않은 DB에서도 여행이 열리게 없으면 기본값
            chat_count=t.get("chat_count", 0), change_count=t.get("change_count", 0),
            pending_change=t.get("pending_change"), current_check=t.get("current_check"))

    def update(self, trip):
        sets = ", ".join(f"{c} = %s" for c in self.STEP_STATE)
        with self._connect() as conn:
            conn.execute("update trips set status = %s, current_seq = %s, finished_at = %s where id = %s",
                         [trip.status, trip.current_seq, trip.finished_at, trip.id])
            with conn.cursor() as cur:
                cur.executemany(
                    # place_id: 읽은 뒤에 대화로 바뀐 단계에 앞 장소의 도착을 적지 않게
                    f"update trip_steps set {sets} where trip_id = %s and seq = %s and place_id = %s",
                    [[getattr(s, c) for c in self.STEP_STATE] + [trip.id, s.seq, s.place_id]
                     for s in trip.steps])
            conn.commit()

    def count_chat(self, trip, limit):
        with self._connect() as conn:
            got = conn.execute("update trips set chat_count = chat_count + 1"
                               " where id = %s and chat_count < %s returning id", [trip.id, limit]).fetchone()
            conn.commit()
        return got is not None

    def save_pending(self, trip, pending):
        from psycopg.types.json import Jsonb

        with self._connect() as conn:
            conn.execute("update trips set pending_change = %s where id = %s and change_count = %s",
                         [Jsonb(pending), trip.id, trip.change_count])
            conn.commit()

    def replace_rest(self, trip, *, change_id, ahead, steps, current_check, leave_last_place_by,
                     return_alert_at):
        from psycopg.types.json import Jsonb

        with self._connect() as conn:
            # 이 줄이 여행을 잠근다: 두 번 눌러도 한 번만, 도착과 겹치면 먼저 온 쪽만
            got = conn.execute(
                "update trips set change_count = change_count + 1, pending_change = null, current_check = %s,"
                " leave_last_place_by = %s, return_alert_at = %s"
                " where id = %s and change_count = %s and status = 'IN_PROGRESS'"
                " and pending_change ->> 'change_id' = %s returning id",
                [Jsonb(current_check), leave_last_place_by, return_alert_at, trip.id, trip.change_count,
                 change_id]).fetchone()
            gone = conn.execute(
                "delete from trip_steps where trip_id = %s and status in ('OPEN', 'LOCKED') returning seq",
                [trip.id]).fetchall() if got is not None else []
            if got is None or sorted(r["seq"] for r in gone) != [s.seq for s in ahead]:
                conn.rollback()
                return False
            self._insert_steps(conn, trip.id, steps)
            conn.commit()
        return True
