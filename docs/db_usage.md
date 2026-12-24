# 장소 DB 쓰는 법 (소영 님·태홍 님용)

- 작성: 이태희(B), 2026-12-21. 코드: `apps/api/app/repo/`, `apps/api/app/opening.py`, `apps/api/app/candidates.py`.
- 한 줄 요약: **`list_candidates(request, repo)`를 부르면 그날 갈 수 있는 검증완료 장소가 `agent_io.Candidate` 목록으로 온다.** DB가 없으면 가짜 데이터로도 돈다.

## 1. 처음 한 번 (각자 PC)

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install -r apps/api/requirements.txt
.venv\Scripts\python -m pip install -e packages/contracts
```

- 실제 DB를 쓰려면 저장소 루트에 `.env`를 만들고 `DATABASE_URL=` 한 줄을 넣는다.
  값(Supabase Session pooler 주소)은 이태희가 팀 채팅이 아닌 **개인 메시지**로 따로 준다. `.env`는 커밋하지 않는다.
  - 비밀번호에 `@ # / ? :` 같은 글자가 있으면 주소에서는 `%40 %23 %2F %3F %3A`처럼 바꿔 써야 한다. 안 바꾸면 접속 주소가 깨진다.
- `.env`가 없으면 `get_place_repo()`가 **가짜 개발용 데이터**(`apps/api/tests/fixtures/places_dev.json`, "가짜 장소 A 박물관" 같은 지어낸 장소 14곳)를 돌려주고 경고 로그를 남긴다. 모두 대전 장소라 이 상태로 서버를 켜면 코스는 나오지 않는다 (12/24부터 대전에서는 코스를 만들지 않는다).

## 2. 코드에서 부르기

```python
from datetime import date, datetime
from agent_io import GenerateRequest
from app.clock import KST
from app.candidates import list_candidates, NoRegionAvailable
from app.repo import get_place_repo

repo = get_place_repo()          # .env에 DATABASE_URL 있으면 Supabase, 없으면 가짜 데이터
req = GenerateRequest(
    male_count=1, female_count=1, budget_per_person=30000,
    trip_date=date(2026, 12, 28),
    depart_after=datetime(2026, 12, 28, 9, 0, tzinfo=KST),
    return_by=datetime(2026, 12, 28, 21, 0, tzinfo=KST),
    intensity="NORMAL", reveal_mode="PARTIAL", seed=1,
)
res = list_candidates(req, repo)   # 지역을 직접 정하려면 region="대전"
res.region       # 고른 지역 1곳
res.candidates   # list[agent_io.Candidate], 점수 높은 순
res.excluded     # [{place_id, name, reason}] 뺀 장소와 이유 (로그·프롬프트 디버그용)
```

- 지역 고르기 (decisions.md 기본안): 환경변수 `DEMO_REGION`이 있으면 그 지역. 없으면 켜진 지역 중 `seed`로 하나.
  켜진 지역 = 검증완료 `region_min_verified`곳 이상 + 맛집·카페 `region_min_food`곳 이상 (rules.json). 하나도 없으면 `NoRegionAvailable`.
- 후보 조건: status='검증완료', 좌표 있음, 머무는 시간 있음, 이용료를 앎(맛집·카페는 0으로 봄. 예산과는 견주지 않음), 그날 휴무 아님, 그날 운영시간을 앎.
  - 맛집·카페는 이용료 빈칸을 0원(입장료 없음)으로 본다. 다른 장소는 빈칸이면 뺀다.
  - 휴무 규칙을 모르는 장소(open_all_year NULL)는 넣되 점수를 0.3 낮춘다 (결정 전 임시).
- `Candidate.open_windows`: 그날 여는 구간 (KST). 브레이크 타임이면 구간이 2개. `last_entry_at`이 없으면 그 구간의 닫는 시각까지.
  상시 개방이면 `open_windows=[]`, `always_open=True`.
- `score`는 1차 제안(덜 알려진 곳 +0.5, 로컬 가게 +0.2, 휴무 모름 -0.3). 일행 유형 가중치는 규칙이 정해지면 넣는다.

## 3. 테스트에서 (DB 없이)

```python
from app.paths import REPO_ROOT
from app.repo import FakePlaceRepo

repo = FakePlaceRepo.from_json(REPO_ROOT / "apps/api/tests/fixtures/places_dev.json")
```

- 직접 장소를 만들고 싶으면 `FakePlaceRepo([place_from({...}, hours=[...], closures=[...])], holidays=[...])`.
  예시는 `apps/api/tests/test_candidates.py`.
- 가짜 데이터의 요일별 결과: 월요일(12/21·12/28)은 A 박물관·B 미술관·F 고택·H 찻집·I 국밥집이 쉰다. 12/28은 G 전시관도(넷째 월요일). 1/1은 F 고택이 쉰다.

## 4. 그 밖에 저장소에서 읽을 수 있는 것

| 메서드 | 돌려주는 것 |
| --- | --- |
| `repo.places(region=None, verified_only=True)` | `Place` 목록 (운영시간 `hours`, 휴무 `closures`, 미션 재료 `missions` 포함) |
| `repo.place(place_id)` | `Place` 하나 (상태 상관없이) |
| `repo.holidays()` | 공휴일 (2026-12-25, 2027-01-01) |
| `repo.direct_routes(a=None, b=None)` | a에서 b로 바로 가는 차 (서울·부산 등 출발지로만 쓰는 곳 포함). 없으면 대전에서 갈아탄다 (`app.validator.rides.plan_rides`) |
| `repo.transit_routes(region=None)` | 대전 ↔ 지역 교통 (가는 편·오는 편, 막차, 시각표 `departures`). 그날 다니는 차는 `app.timetable.runs_on(route, date)` |

- 태그·미션 재료: `Place.tag_material`, `Place.story`, `Place.missions` (퀴즈는 `answer_verified=False`면 쓰지 않는다).
- `Place.story`는 TourAPI 공통정보 조회(detailCommon2)의 **개요(overview) 원문**이다 (`scripts.ingest.tourapi_overview`, 출처는 `note`의 'TourAPI detailCommon2 contentid=…'). 공식 소개글이라 사실 재료로 쓸 수 있지만,
  **장소 이름·지역 이름이 들어 있으니 키워드 태그로 그대로 옮기면 안 된다** (태그 만들기는 A6). 저작권 표시는 공공누리 제1유형(출처 표시) — README에 'TourAPI(한국관광공사)' 출처를 적는다.
- 그날 열었는지만 따로 보고 싶으면 `app.opening.day_status(place, date, HolidayCalendar(repo.holidays()), config.rules())`.

## 5. 실제 DB 상태 확인 (이태희)

```powershell
.venv\Scripts\python -m scripts.db_setup            # 마이그레이션 + seed + 노션 가져오기 + 직접 입력 좌표 + 점검
.venv\Scripts\python -m scripts.db_setup --check    # 바꾸지 않고 점검만
.venv\Scripts\python -m scripts.smoke_db --date 2026-12-28 --region 대전
```

## 6. 지금 데이터 상태 (12/21)

- 실제 DB(Supabase): 장소 101, 운영시간 100, 휴무 86, 미션 101, 교통 8, 공휴일 2. RLS 모두 켜짐, 공개 정책 없음.
- 좌표: 91곳 (모두 TourAPI). 자동 일치 73곳 + 사람이 후보에서 고른 18곳(`data/raw/coords_tourapi_pick.csv`).
- 이야기 재료(`story`): TourAPI 개요로 91곳(검증완료 68곳 전부). 태그 재료(`tag_material`)는 노션 원본에 17곳뿐이라 검증완료 중 57곳이 비어 있다 — 둘 다 빈 검증완료 장소는 0곳.
- **검증완료 68곳.** 지역 켜짐: 대전 15·공주 13·부여 14·청주 16. **세종은 꺼짐** (검증완료 10곳이지만 맛집이 2곳뿐, 기준 3곳).
  → `DEMO_REGION`을 안 주면 이 네 지역 중 seed로 하나가 골라진다.
- 좌표가 아직 없는 노션 '검증 완료' 4곳: 대전 클라이밍짐리드·타슈 갑천변 라이딩, 부여 백마강길, 세종 부강옥.
  TourAPI에 없어 `data/raw/coords_manual.csv`에 공식 출처 좌표를 넣어야 한다. 부강옥이 들어가면 세종도 켜진다.
- 운영시간 원문에 '출처 간 차이'·'점포별'·'확인 필요'가 있는 장소는 운영시간을 비워 두어 그날 후보에서 빠진다 (`scripts/ingest/out/parse_failures.csv`).
- 실제 DB 후보 수 (`scripts.smoke_db`):

| 지역 | 12/28(월) | 12/29(화) |
| --- | --- | --- |
| 대전 | 5 | 10 |
| 공주 | 9 | 12 |
| 부여 | 8 | 11 |
| 청주 | 5 | 14 |
| 세종 (꺼짐, region= 지정 시) | 7 | 9 |

  월요일은 휴관이 많아 후보가 적다.
