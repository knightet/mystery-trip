# AGENTS.md — Mystery Trip (미스터리 당일치기 여행 에이전트)

이 파일은 사람과 AI 코딩 에이전트(Claude Code, Codex, Cursor 등)가 모두 따르는 작업 규칙이다.
작업을 시작하기 전에 이 파일, 작업할 폴더의 AGENTS.md, docs/spec.md, docs/decisions.md를 읽는다.

> 이 저장소의 글 문서(AGENTS.md, CLAUDE.md, .claude/skills/, docs/spec.md, docs/decisions.md)는
> 대회 시작(2026-12-21 02:00 KST) 전에 준비한 것이다. 코드는 모두 그 뒤에 썼다.
> README에 "대회 전에 준비한 문서·장소 데이터"와 "대회 중에 쓴 코드"를 나눠 적는다.

## 프로젝트 한 줄
목적지를 숨긴 채 다음 장소를 키워드 태그로 알려 주고, 도착하면 장소 이름과 선택 미션을 여는
안드로이드 앱(Kotlin) + API 서버. 대전과 주변 지역의 당일치기 코스(출발·돌아올 위치는 사용자가 고름, 기본 대전)를 AI가 팀이 모은 장소 풀 안에서 짜고,
규칙 코드로 검증한다.

## 먼저 읽을 것
- 노션은 볼 수 없다. docs/spec.md(기획 요약)와 docs/decisions.md(회의 결정)를 먼저 읽는다.
- 거기 없는 사실은 지어내지 말고 작업 요청자에게 묻는다.
- 문서·스킬과 작업 프롬프트가 서로 다르면 멈추고 묻는다.
- docs/decisions.md 12/20 표의 "결정" 칸이 비어 있으면 멈추지 말고 "기본안" 칸대로 진행한다. PR 설명에 "기본안으로 진행(안건 n)"이라고 적는다. 기본안도 없으면 그때 멈추고 묻는다.

## 팀과 담당 구역
| 담당 | 역할 | 수정 가능한 폴더 |
|---|---|---|
| A 임소영 | AI·에이전트 | apps/api/app/agent/, apps/api/tests/agent/, prompts/, eval/ |
| B 이태희 | 백엔드·API·데이터·배포 | apps/api/ (app/agent·tests/agent 제외), db/, scripts/, data/, render.yaml |
| C 민태홍 | 안드로이드 앱·UX·데모 | apps/android/ |
| 세 명 공동 | 계약 | packages/contracts/ (바꿀 때는 contract-change 스킬 절차, 3명 승인) |
| 세 명 공동 | 문서 | docs/ (누구나 자기 문서를 추가·수정, 리뷰 1명. decisions.md의 "결정" 칸은 3명 합의 후) |
| 세 명 공동 | 공유 파일 | apps/api/requirements.txt (누구나 맨 아래에 한 줄 추가만, 이태희 리뷰), .env.example (누구나 변수 이름 추가만) |
| 세 명 공동 | 규칙 | AGENTS.md, CLAUDE.md, README.md, .claude/skills/, .github/ (3명 합의 후) |

에이전트 규칙:
- 지금 작업하는 사람의 담당 폴더만 수정한다. 요청자가 누구인지 모르면 먼저 묻는다.
- 다른 담당 폴더를 바꿔야 하면 수정하지 말고, 작업 끝에 "다른 담당자에게 요청할 변경"으로 파일·이유·제안을 적는다.
- 다른 사람의 열린 PR 브랜치에 커밋하지 않는다.
- 대규모 포맷 변경, 파일 이동, 의존성 메이저 업그레이드는 요청받은 경우만 한다.
- 대회 전 임시 코드는 복사하지 않는다. 구조만 참고해 새로 쓴다.
  (대회 전 앱 코드를 어떻게 다룰지는 12/20 결정 대기 — docs/decisions.md를 따른다.)

## 폴더 구조
```
apps/android              Kotlin + Jetpack Compose + 카카오맵 Android SDK v2 (C)
apps/api                  FastAPI (Python 3.11) (B)
apps/api/app/agent        코스 조합(LLM), 태그·미션 생성 (A)
apps/api/app/validator    검증 엔진. 규칙 코드, LLM 호출 금지 (규칙 값은 A, 구현은 B)
apps/api/app/transit      이동 시간: 거리 추정 기본, 데모 구간만 TMAP, ODsay 보조.
                          카카오 대중교통은 화면 표시용 실시간 조회만 (저장 X)
apps/api/app/clock.py     now_kst(). 현재 시각은 여기서만 얻는다
packages/contracts        openapi.yaml, config/*.json, agent_io/, examples/*.json
db/migrations             SQL 마이그레이션 (번호순. 머지된 파일은 고치지 않고 새 번호로 추가)
db/seed                   데모·공휴일 데이터
scripts/ingest            노션 CSV 가져오기, TourAPI 좌표, 카카오 id, coverage 점검
scripts/smoke_*.py        실서버 확인 (pytest와 따로)
prompts                   LLM 프롬프트 (파일명에 버전 번호, 예: course_planner_system.v3.md)
eval                      홀드아웃 측정
docs                      spec.md, decisions.md, deploy.md 등
data/raw                  노션 내보내기 CSV (커밋 금지)
```

## 공동 계약 (가장 중요)
- API 모양은 packages/contracts/openapi.yaml 하나만 믿는다.
- AI 파이프라인과 서버가 주고받는 모양(Candidate, PlanDraft, ValidationResult, 도구 3개 list_candidates·get_travel·validate_plan의 입출력)은
  packages/contracts/agent_io 하나만 쓴다.
- 앱 모델: C1 프롬프트는 kotlinx.serialization 손 작성이다. 생성(openapi-generator)으로 바꿀지는 결정 대기 — docs/decisions.md를 따른다.
- 계약을 바꾸는 PR은 제목에 [contract], 3명 모두 승인 후 머지한다. 머지되면 팀 채팅에 알린다.
- DB 스키마는 db/migrations의 새 파일로만 바꾼다. [db] 태그, 이태희 + 1명 승인.
- DB는 psycopg 3 + DATABASE_URL(Supabase Session pooler)로만 접근한다. 서버가 service role로만 접근하고, 모든 테이블 RLS를 켜고 공개 정책은 두지 않는다.
- 지역·카테고리·일정 강도·공개 방식은 packages/contracts/config/*.json에서만 바꾼다. 코드에 하드코딩 금지.
- 규칙 숫자(귀가 여유, 동절기, 입장 마감 기본값, 환승 여유, 도보 최대, 거리 보정 등)는
  packages/contracts/config/rules.json에서만 읽는다. 코드에 숫자를 직접 쓰지 않는다.

## 숨김 규칙
- 잠긴 단계의 장소 이름·하차 정류장은 서버 응답에 키 자체가 없다 (null이 아님).
- 잠긴 단계의 좌표·경로를 응답에 어떻게 줄지는 docs/decisions.md의 12/20 결정을 따른다. 없으면 멈추고 묻는다.
- 경로 결과에 목적지 이름이 들어 있으면 화면에서 뺀다.
- 숨김 처리는 serialize_public_step(여행 단계), serialize_card(코스 카드) 한 곳에서만 한다.
- 앱은 서버가 주지 않은 정보를 추측하거나 하드코딩해 보여 주지 않는다.

## 데이터 규칙
- AI는 DB 장소 풀에 있는 place_id만 쓴다. 장소를 지어내지 않는다. 코스에는 status='검증완료' 장소만 쓴다.
- 장소 상태 값: 검증완료 / 확인필요 / 조사중 / 제외.
- 시간·예산·휴무·막차 계산은 validator 코드가 한다. 프롬프트로 계산시키지 않는다.
- 카카오 API 데이터는 저장하지 않는다. 저장해도 되는 것은 kakao_place_id와 kakao_place_url(place_url)뿐이다.
  나머지(좌표·이름·길찾기 결과)는 화면에 실시간으로만 보여 준다. 지도 위 카카오 로고를 가리지 않는다.
- 장소 좌표는 TourAPI(mapx/mapy) 또는 팀이 직접 입력한 값만 쓴다.
- travel_cache에는 TMAP 결과(24시간 미만)와 팀 측정값만 넣는다. 카카오 결과는 넣지 않는다.
- 지도·포털 크롤링 금지. 공공데이터는 출처(source_url)와 확인일(checked_at)을 같이 저장한다.
- 사용자 위치와 미션 사진은 서버에 저장하지 않는다. 도착 판정은 반경 안인지만 보고 버린다.
  사진 AI 판정을 넣기로 하면(12/20 결정 대기) 판정에 보낸 사진은 판정 직후 버린다.

## 비밀값
- 앱에 들어가는 키는 카카오 네이티브 앱 키 하나뿐이다. apps/android/local.properties → BuildConfig로 읽는다.
- 그 밖의 키(LLM, Supabase service role, 카카오 REST, TMAP, ODsay, 공공데이터포털, 기상청)는 서버 .env에만 둔다.
  배포 서버는 Render 대시보드에 같은 이름으로 넣는다. render.yaml에는 이름만.
- .env, .env.local, local.properties, *.jks는 커밋 금지. 새 환경변수는 .env.example에 이름만 추가하고 PR 설명에 적는다.
- 키 값을 코드, 테스트, 로그, 노션, PR 설명, 이슈, 채팅에 붙여 넣지 않는다.
- 키가 커밋되면 즉시 팀에 알리고 키를 재발급한다 (기록 삭제만으로는 부족).

## 시간대
- 날짜·시각은 전부 Asia/Seoul이다. Render 서버는 UTC라서 그대로 쓰면 요일·막차가 9시간 틀린다.
- 현재 시각은 apps/api/app/clock.py의 now_kst() 하나로 얻는다. DEMO_DATE 환경변수가 있으면 그 날짜를 쓴다.
- 앱 화면의 시각도 KST로 보여 준다.

## LLM
- 모델은 12/20 결정 대기 (Gemini / GPT) — docs/decisions.md를 따른다.
- 코드에 모델 이름을 쓰지 않는다. LLM_MODEL 환경변수로만 받는다. 키는 LLM_API_KEY (서버만).

## 실행·테스트
- 준비 (저장소 루트, 처음 한 번): `py -3.11 -m venv .venv` → `.venv\Scripts\python -m pip install -r apps/api/requirements.txt` → `.venv\Scripts\python -m pip install -e packages/contracts`
- 가상환경은 activate하지 않고 `.venv\Scripts\python -m ...`로 부른다 (PowerShell 실행 정책 오류를 피함).
- 서버: `cd apps/api` 후 `..\..\.venv\Scripts\python -m uvicorn app.main:app --reload` (앱에서 붙을 때는 `--host 0.0.0.0 --port 8000`)
- 서버 완료 전 (저장소 루트): `.venv\Scripts\python -m ruff check apps/api eval` 와 `.venv\Scripts\python -m pytest apps/api -q`
- pytest 설정은 apps/api/pyproject.toml (pythonpath = ["."], testpaths = ["tests"]). 루트에서 돌려도, apps/api에서 돌려도 같다.
- agent_io는 `pip install -e packages/contracts`로 설치해 `from agent_io import ...`로 쓴다. config/*.json·prompts/는 app/paths.py의 REPO_ROOT 기준으로 읽는다.
- 앱 완료 전: `cd apps/android && ./gradlew assembleDebug test`
- 계약: openapi.yaml은 redocly lint(npx로 실행), examples/*.json은 스키마 검증 통과
- pytest는 네트워크와 실제 DB 없이 돈다. 외부 API는 녹화한 응답(fixtures), DB는 가짜 저장소로 바꿔 끼운다.
- 실제 키를 쓰는 테스트는 @pytest.mark.live로 표시하고 CI에서 뺀다. 실서버 확인은 scripts/smoke_*.py로 따로 한다.
- 에이전트는 작업을 끝내기 전에 자기 폴더의 테스트·린트를 실행하고 결과를 보고한다.

## 브랜치·커밋·PR
- main은 보호 브랜치. 직접 푸시 금지 (B0 첫 푸시만 예외, 그 직후 보호를 켠다).
- CI는 모든 PR에서 돈다 (경로 필터 없음). 필수 검사는 "api" 하나.
- 앱·계약·시간표가 바뀐 PR에서는 앱 테스트와 빌드("app")도 돈다. 필수는 아니지만 실패하면 고치고 머지한다.
- 브랜치: 담당 글자(a/b/c)/영역-주제. 예) a/agent-planner-loop, b/api-trips, c/android-trip-screen
- 커밋: Conventional Commits `type(scope): 설명` (한국어 설명 가능)
  - type = feat | fix | refactor | test | docs | chore | data
  - scope = android | api | agent | validator | transit | db | contracts | ingest | eval | infra | docs
  - 예) feat(agent): 검증 실패 이유로 재조합 루프 추가
- 프롬프트 하나 = 브랜치 하나 = PR 하나. PR은 작게 (가능하면 400줄 이하). PR 설명에 프롬프트 번호(B0–B12 · A1–A9 · C0–C10)를 적는다.
- 머지 조건: CI 통과 + 리뷰 1명 승인, Squash merge.
  - [contract] (packages/contracts): 3명 모두 승인
  - [db] (db/migrations): 이태희 + 1명 승인
- 머지 전 `git merge main`으로 main을 당겨 충돌을 내 브랜치에서 해결한다 (rebase·강제 푸시 금지. squash merge라 기록은 깔끔하다). 남의 폴더 충돌이면 그 담당자와 같이 푼다.

## 멈출 때
- 같은 오류를 3번 고쳐도 안 되면 멈추고, 시도한 것과 원인 추정을 적는다.

## 에이전트 작업 보고 형식
작업이 끝나면 한국어로:
1. 바꾼 파일 목록
2. 실행 방법
3. 테스트 결과 (명령과 통과 여부)
4. 남은 문제·가정
5. 다른 담당자에게 요청할 변경 (없으면 "없음")

## 하루 흐름 (12/21–12/24)
- 09:00 체크인 (15분): 어제 머지된 것, 오늘 프롬프트 번호, 계약 변경 예정
- 12:30–13:30 점심
- 17:30 셋이 통합·내일 계획 (통합 시각은 12/20 결정 대기: 17:30 / 21:00 — docs/decisions.md를 따른다)
- 12/24 17:30 기능 동결. 이후는 버그 수정만. 12/25–12/27 여유·README 마무리·제출

## 대회 규정 (ForgeHacks)
- 코드 작성과 커밋은 2026-12-21 02:00 KST 이후에만 한다.
- 제출 마감: 12/27 12:00 PM ET = 2026-12-28 02:00 KST. 팀 목표 12/27 완료.
- README에 12/21 이전 준비물(기획서·장소 데이터·설계 문서·이 규칙 문서)과 이후 코드를 나눠 적는다.

## 스킬
작업 설명서는 .claude/skills/<이름>/SKILL.md 에 있다. 작업이 아래와 맞으면 먼저 그 파일을 읽는다.
- 확정 기획 확인: trip-spec
- 장소 데이터: place-pool / 코스 생성: course-planner / 검증 규칙: course-validator
- 키워드 태그·미션: tags-missions / 공개·숨김·도착: reveal-rules / 외부 API: external-api
- 계약·DB 변경: contract-change / PR 점검: pr-review / 데모·제출: demo-submission
