"""서버 ↔ AI 파이프라인 모양 (docs/contract_draft.md 4장).

- 서버(B5·B6·B7·B9)와 AI 파이프라인(A)은 이 모델만 주고받는다.
- 시각은 KST(+09:00)가 붙은 datetime, 금액은 원 단위 정수(1인 기준).
- 모르는 칸은 받지 않는다(extra="forbid"): 모양이 어긋나면 바로 오류로 드러나게.
- Python 3.10 호환.
"""

from __future__ import annotations

from datetime import date
from typing import Literal, Protocol
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Intensity = Literal["HARD", "NORMAL", "RELAXED"]
RevealMode = Literal["FULL", "PARTIAL", "RANDOM"]
Lang = Literal["ko", "en"]
MissionType = Literal["사진", "찾기", "퀴즈", "구매·체험", "기록", "게임"]
FailureRule = Literal["CLOSED", "HOURS", "RETURN", "BUDGET", "TRAVEL", "POOL"]
FixHint = Literal["REPLACE_PLACE", "DROP_PLACE", "REORDER", "SHORTEN_STAY", "START_EARLIER"]
TimelineKind = Literal["MOVE", "STAY"]
TravelProvider = Literal["estimate", "tmap"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- 요청 ----------


class MapPoint(_Model):
    """고른 출발·도착 위치의 좌표. 요청을 처리하는 동안만 쓰고 저장·로그하지 않는다."""

    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class GenerateRequest(_Model):
    """POST /courses/generate 요청과 같은 칸 (contract_draft 2-1). 지역·테마는 없다."""

    male_count: int = Field(ge=0)
    female_count: int = Field(ge=0)
    budget_per_person: int = Field(ge=0)
    trip_date: date
    depart_after: AwareDatetime
    return_by: AwareDatetime
    intensity: Intensity
    reveal_mode: RevealMode
    seed: int | None = None
    lang: Lang = "ko"
    # 출발·도착 (12/22). 지역 이름은 config/regions.json name_ko. 안 보내면 예전처럼 대전 출발·대전 도착
    start_region: str = "대전"
    end_region: str | None = None  # 안 보내면 출발 지역과 같다 (아래에서 채운다)
    start_point: MapPoint | None = None
    end_point: MapPoint | None = None
    redraw_of: UUID | None = None  # 다시 뽑기 (12/24): 바로 앞 결과의 generation_id

    @model_validator(mode="after")
    def _end_like_start(self) -> GenerateRequest:
        if self.end_region is None:
            self.end_region = self.start_region
        return self

    @model_validator(mode="after")
    def _party_not_empty(self) -> GenerateRequest:
        if self.male_count + self.female_count < 1:
            raise ValueError("male_count + female_count must be >= 1")
        return self


# ---------- 후보 ----------


class OpenWindow(_Model):
    """그 날짜에 여는 구간."""

    open_at: AwareDatetime
    close_at: AwareDatetime
    last_entry_at: AwareDatetime | None = None


class Candidate(_Model):
    """list_candidates 결과 한 줄 (4-1)."""

    place_id: str
    name: str
    region: str
    categories: list[str] = Field(min_length=1, max_length=2)
    hidden_level: int = Field(ge=1, le=3)
    indoor: bool
    local_shop: bool
    stay_min: int = Field(ge=0)
    fee_adult: int = Field(ge=0)
    # 검증완료 장소는 좌표가 있어야 하지만, 좌표 입력(B4) 전 예시는 null이다.
    lat: float | None
    lng: float | None
    open_windows: list[OpenWindow]
    always_open: bool
    score: float
    tag_material: str | None = None


# ---------- 조합안 ----------


class PlanStop(_Model):
    place_id: str
    stay_min: int = Field(ge=0)


class PlanDraft(_Model):
    """LLM 조합 결과 한 안 (4-2). stops는 방문 순서대로, 개수 = intensity 장소 수."""

    region: str
    title: str
    stops: list[PlanStop] = Field(min_length=1)


# ---------- 검증 ----------


class ValidationFailure(_Model):
    rule: FailureRule
    place_id: str | None
    message_ko: str
    fix_hint: FixHint


class TimelineItem(_Model):
    kind: TimelineKind
    place_id: str | None = None
    from_id: str | None = None
    to_id: str | None = None
    mode: str | None = None
    start_at: AwareDatetime
    end_at: AwareDatetime
    is_estimate: bool


class ValidationCost(_Model):
    """1인 기준. total = transit + admission. 예산(BUDGET)은 transit만 본다 (12/23 결정).

    food_estimate는 안건 6 결정(12/21)으로 항상 0 (식비는 예산에 넣지 않음, 카드에도 없음).
    """

    transit: int = Field(ge=0)
    admission: int = Field(ge=0)
    food_estimate: int = Field(ge=0)
    total: int = Field(ge=0)
    is_estimate: bool


class ValidationResult(_Model):
    """validate_plan 결과 (4-3). failures가 비면 passed=true."""

    passed: bool
    failures: list[ValidationFailure]
    timeline: list[TimelineItem]
    cost: ValidationCost
    leave_last_place_by: AwareDatetime
    return_alert_at: AwareDatetime

    @model_validator(mode="after")
    def _passed_matches_failures(self) -> ValidationResult:
        if self.passed != (len(self.failures) == 0):
            raise ValueError("passed must be true exactly when failures is empty")
        return self


# ---------- 이동 ----------


class TravelLeg(_Model):
    """get_travel 결과 (4-4, 제안). from_id·to_id는 place_id 또는 'terminal:대전역' 같은 터미널 키."""

    from_id: str
    to_id: str
    mode: str
    minutes: int = Field(ge=0)
    distance_m: int = Field(ge=0)
    fare: int = Field(ge=0)
    depart_at: AwareDatetime
    arrive_at: AwareDatetime
    provider: TravelProvider
    is_estimate: bool


# ---------- 파이프라인 결과 ----------


class PlanResult(_Model):
    """generate_courses 결과 (4-6). ok=false면 서버(B7)가 예시 코스로 채운다."""

    ok: bool
    plans: list[PlanDraft]
    checks: list[ValidationResult] = Field(default_factory=list)
    failures: list[ValidationResult] = Field(default_factory=list)
    attempts: int = Field(ge=0)


# ---------- 태그·미션 ----------


class MissionMaterial(_Model):
    """place_missions 한 줄."""

    type: MissionType
    prompt_material: str
    answer: str | None = None
    answer_verified: bool = False


class StepMaterial(_Model):
    """make_tags_missions 입력 한 단계 (4-6). 서버 B9가 DB에서 채운다."""

    seq: int = Field(ge=1)
    place_id: str
    categories: list[str] = Field(min_length=1, max_length=2)
    tag_material: str | None = None
    story: str | None = None
    missions: list[MissionMaterial] = Field(default_factory=list)


class Mission(_Model):
    """계약(openapi Mission)과 같은 모양."""

    mission_id: str
    type: MissionType
    prompt: str
    skippable: bool = True


class StepTagsMissions(_Model):
    """make_tags_missions 출력 한 단계: tags와 missions (lang 한 언어)."""

    seq: int = Field(ge=1)
    tags: list[str]
    missions: list[Mission]


# ---------- 대화로 일정 바꾸기 (12/23) ----------


class ChatTurn(_Model):
    """지난 대화 한 줄 (계약 openapi ChatTurn). 저장하지 않는다."""

    role: Literal["USER", "GUIDE"]
    text: str = Field(min_length=1)


class ChatStep(_Model):
    """아직 가지 않은 단계에서 여행자가 지금 볼 수 있는 것만. place_id·좌표·정류장은 칸 자체가 없다."""

    seq: int = Field(ge=1)
    status: Literal["OPEN", "LOCKED"]
    name: str | None = None  # FULL만
    category: str | None = None  # FULL·PARTIAL만
    tags: list[str] = Field(default_factory=list)  # OPEN만


class ChatView(_Model):
    """understand_chat 입력. AI가 보는 것은 이것이 전부다."""

    lang: Lang
    reveal_mode: RevealMode
    steps: list[ChatStep]
    history: list[ChatTurn] = Field(default_factory=list)
    message: str = Field(min_length=1)


class ChatIntent(_Model):
    """understand_chat 출력: 여행자가 바라는 것. 장소·시각·돈은 없다 (서버가 고르고 검증한다)."""

    kind: Literal["CHANGE", "UNCLEAR", "SECRET", "OFF_TOPIC"]
    action: Literal["SWAP", "DROP"] | None = None
    seq: int | None = None
    indoor: bool | None = None
    want_categories: list[str] = Field(default_factory=list)
    avoid_categories: list[str] = Field(default_factory=list)
    free_only: bool = False
    nearer: bool = False
    echo: str = ""  # 알아들었다는 짧은 한 문장


# ---------- 도구 3개 입출력 (4-4) ----------


class ListCandidatesInput(_Model):
    request: GenerateRequest


class ListCandidatesOutput(_Model):
    """한 지역의 후보."""

    candidates: list[Candidate]


class GetTravelInput(_Model):
    from_id: str
    to_id: str
    depart_at: AwareDatetime


GetTravelOutput = TravelLeg


class ValidatePlanInput(_Model):
    """plan 하나만. trip_date·예산·인원·return_by는 서버가 tools를 만들 때 묶어 넣는다."""

    plan: PlanDraft


ValidatePlanOutput = ValidationResult


class AgentTools(Protocol):
    """generate_courses(request, tools)에 넘기는 도구 묶음."""

    def list_candidates(self, request: GenerateRequest) -> list[Candidate]: ...

    def get_travel(self, from_id: str, to_id: str, depart_at: AwareDatetime) -> TravelLeg: ...

    def validate_plan(self, plan: PlanDraft) -> ValidationResult: ...
