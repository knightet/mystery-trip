# 서버 배포 (B8, Render)

API 서버(apps/api)를 Render 무료 웹 서비스로 올린다. 설정은 저장소 루트의 `render.yaml` 하나다.
키·비밀값은 `render.yaml`과 이 문서에 쓰지 않는다. 값은 Render 대시보드에만 넣는다.

## 공개 주소 (심사위원용)

| 무엇 | 주소 | 로그인 |
|---|---|---|
| 서버 상태 | https://mystery-trip-api.onrender.com/health | 필요 없음 |
| API 문서 (FastAPI 자동 문서) | https://mystery-trip-api.onrender.com/docs | 필요 없음 |
| 지역 목록 | https://mystery-trip-api.onrender.com/api/v1/regions | 필요 없음 |
| API 계약 원본 | 저장소의 `packages/contracts/openapi.yaml` | — |

- 배포 주소는 `https://mystery-trip-api.onrender.com` 이다 (12/21 첫 배포, 지역 singapore). 아래 명령의 `<배포 주소>`도 이 값이다.
  같은 주소들을 B12 README 링크 목록에 넣는다.
- 무료 서버라 15분 동안 요청이 없으면 잠들고, 다음 첫 요청은 1분쯤 걸린다. 데모 직전에 `/health`를 한 번 열어 둔다.
- `/docs`는 서버 코드에서 자동으로 만든 문서다. 팀이 합의한 계약 원본은 `openapi.yaml`이다.
- API는 `/api/v1` 아래에 있다 (예: `POST /api/v1/courses/generate`). `/health`는 Render 상태 확인용으로 루트에도 있다.

## render.yaml이 하는 일

| 항목 | 값 | 이유 |
|---|---|---|
| 루트 디렉터리 | 저장소 루트 (rootDir 안 씀) | `packages/contracts`(agent_io·config)와 `prompts`가 같이 올라가야 한다 |
| buildCommand | `pip install -r apps/api/requirements.txt && pip install -e packages/contracts` | CI(.github)와 같은 설치 |
| startCommand | `cd apps/api && uvicorn app.main:app --host 0.0.0.0 --port $PORT` | Render가 `PORT`를 정해 준다 |
| healthCheckPath | `/health` | 응답이 없으면 Render가 새 배포를 실패로 본다 |
| PYTHON_VERSION | `3.11.9` | CI와 같은 3.11 |
| plan / region | free / singapore | 한국에서 가장 가까운 Render 지역. 만든 뒤에는 못 바꾼다 |
| 자동 배포 | main 브랜치, `checksPass` | main에서 GitHub CI가 통과한 커밋만 배포한다 |

## 환경변수 (값은 Render 대시보드에만)

`render.yaml`에는 이름만 있고 `sync: false`다. Render는 **블루프린트를 처음 만들 때만** 값을 묻는다.
나중에 바꾸거나 새로 넣을 때는 서비스 화면 → **Environment** 탭에서 넣고 저장한다 (저장하면 다시 배포된다).

| 이름 | 어디에 넣나 | 무엇 | 없으면 |
|---|---|---|---|
| `DATABASE_URL` | Render Environment | Supabase Session pooler 주소 (로컬 .env와 같은 값) | 개발용 가짜 장소로 돈다. **데모에는 꼭 필요** |
| `TMAP_APP_KEY` | Render Environment | TMAP 대중교통 키 | 거리 추정만 쓴다 (`transit_is_estimate`=true) |
| `KAKAO_REST_API_KEY` | Render Environment | 카카오 **REST API** 키 (B9-2 열린 단계 길 안내. 앱의 네이티브 키와 다름) | 길 안내가 `available=false`(NO_KEY)로 답하고 앱은 점선으로 그린다. 700m 이하는 도보 추정 |
| `LLM_API_KEY` | Render Environment | OpenAI API 키 (A 파이프라인이 씀, #78) | `LLM_MODEL`과 둘 다 비어 있으면 임시 조합기가 돈다 |
| `LLM_MODEL` | Render Environment | 모델 이름 (코드에 쓰지 않음) | 위와 같음. 값 `gpt-6-luna` (안건 1, 12/22) |
| `LLM_MAX_OUTPUT_TOKENS` | Render Environment | 출력 토큰 상한 (추론 토큰 포함). 예: `4000` | **모델·키만 넣고 이것을 비우면 모든 AI 호출이 설정 오류로 실패해 예시 코스만 나간다**. 세 개를 같이 넣는다 |
| `TRIP_CHAT` | Render Environment | `on`이면 여행 중 대화로 일정 바꾸기를 켠다. **DB에 `0007_trip_chat.sql`을 먼저 적용하고 켠다** | 꺼짐 (앱에 버튼이 나오지 않는다) |
| `ADMIN_TOKEN` | Render Environment | 관리용 토큰 (관리 API가 생기면 씀) | 지금은 영향 없음 |
| `DEMO_DATE` | Render Environment | 데모 날짜 `YYYY-MM-DD`. 서버의 "오늘"이 이 날짜가 된다 (시각은 지금 시각) | 실제 오늘(KST) |
| `DEMO_REGION` | Render Environment | **데모 녹화·리허설 때만** 넣는다. 하나(`대전`) 또는 쉼표로 여럿(`대전,부여,공주`). 있으면 그 지역 안에서만 모자 지역을 고른다 (데이터 기준 미달 지역은 뺀다) | **평소 값: 비워 둠(변수 삭제).** 켜진 지역 중 데이터 기준을 넘는 곳 전체에서 고른다 |
| `PYTHON_VERSION` | render.yaml에 값까지 있음 | 3.11.9 | — |

- 서버에 넣지 않는 키: `TOUR_API_KEY`, `TOUR_API_SEARCH_URL`, `SUPABASE_*`는
  지금 데이터 가져오기 스크립트(로컬)만 쓰거나 서버 코드가 아직 안 쓴다. 서버 코드가 쓰기 시작하면 이 표와 `render.yaml`에 이름을 더한다.
- 값을 비워 둬도 되는지 Render 문서에 적혀 있지 않다. 처음 만들 때 빈 칸이 안 되면 그 변수는 지우고 만든 뒤 Environment 탭에서 더한다.
- `DEMO_DATE` 형식이 틀리면(예: `12/23`) 요청마다 오류가 난다. `2026-12-23`처럼 쓴다.
- `DEMO_REGION`이 남아 있으면 평소 생성도 그 지역만 나온다 (12/22~ 배포 서버가 늘 대전만 나온 이유).
  지금 걸려 있는지는 `GET /api/v1/regions`로 본다: `DEMO_REGION`이 있으면 그 지역만 `enabled: true`다.

### 카카오 길찾기 켜기 (B9-2) — ✅ 12/22 완료

길 안내(`GET /api/v1/trips/{code}/steps/{seq}/route`)는 카카오 대중교통·도보 경로 API를 서버에서 부른다.
키 값은 Render와 로컬 `.env`에만 넣는다.

1. 카카오 개발자 콘솔 → 팀 앱 → [제품 설정] > [카카오맵] > [사용 설정] 상태 **ON** (12/21 로컬 키로 호출되는 것 확인함).
2. 앱 키의 **REST API 키**를 Render Environment `KAKAO_REST_API_KEY`에 넣는다 (로컬 `.env`에는 이미 있음).
   - 12/22 넣음. 배포 서버에서 대전 여행 2번 단계 길 안내가 `available: true`, `provider: KAKAO`로 오는 것 확인.
3. 확인 (카카오 1건 씀): `.venv\Scripts\python -m scripts.smoke_route`
   - `available: true`, `provider: KAKAO`면 끝. `UPSTREAM_ERROR`면 사용 설정·키를 다시 본다.
- 한도: 하루 무료 대중교통 1,000건·도보 1,000건 (카카오 쿼터 문서). 서버는 `rules.json kakao_route_daily_cap`까지만 부르고,
  넘으면 `available=false`(LIMIT). 무료 쿼터는 카카오맵을 처음 켠 앱 하나에만 준다.
- 저장하지 않는다: 카카오 결과는 DB에도 서버 메모리에도 두지 않고 요청마다 새로 부른다 (AGENTS.md 데이터 규칙).
- 도착지 이름(`e_name`)은 보내지 않고, 마지막 하차 정류장·안내 문장·`landingURL`은 앱에 주지 않는다.

## 데모 날짜로 체험하기 (대전 근처가 아니어도)

- 서버 쪽: `DEMO_DATE`를 넣으면 서버의 현재 날짜(now_kst)가 그날이 된다. 데모 녹화 때만 `DEMO_REGION`으로 지역을 정한다 (여럿이면 쉼표). 끝나면 지운다.
  - 값 예: `DEMO_DATE=2026-12-23` — 예시 코스 4개(`db/seed/example_courses.json`)를 검사한 날짜다. 실제 값은 데모 계획에 맞춰 태희 님이 정한다.

### 데모 값 (B11, 안건 9 기본안 '대전 D1만')

| 변수 | 데모 값 | 이유 |
|---|---|---|
| `DEMO_DATE` | `2026-12-23` (지금 Render 값 그대로) | 수요일. 데모 코스 D1·D2 장소가 모두 열고 검증을 통과한다. 12/25·12/31·1/1을 피한다 |
| `DEMO_REGION` (평소) | **비워 둠 (Render에서 변수 삭제)** | 켜진 지역 중 데이터 기준을 넘는 곳(12/22 DB: 대전·공주·부여·청주·논산·금산·옥천·영동·무주·김제)에서 seed로 고른다. 한 지역에서 3개를 못 채우면 다음 지역으로 넘어간다 |
| `DEMO_REGION` (데모 녹화·리허설) | `대전` (안건 9 기본안: 데모 코스는 대전 D1). 녹화가 끝나면 다시 지운다 | 12/22에 `대전`을 넣어 두었더니 평소 생성도 늘 대전만 나왔다 (앱 #97 대전 밖 교통 카드도 확인할 수 없었음) |

- Render에서 바꾸는 법: 서비스 → **Environment** → `DEMO_REGION` 줄 삭제(또는 값 입력) → 저장. 저장하면 다시 배포된다.
  바꾼 뒤 `GET /api/v1/regions`에서 켜진 지역 수로 확인한다 (평소 10곳, 데모 녹화 때 `대전` 1곳).
- 지역마다 코스 3개가 나오는지 점검 (DB 읽기만, LLM·TMAP 호출 없음): `.venv\Scripts\python scripts\check_regions.py --date 2026-12-23`
- 데모 코스: `db/seed/example_courses.json`의 `DEMO-D1`(원도심, 월요일에도 엶), `DEMO-D2`(검증 장면용, 이응노미술관 포함).
  장소 값 사본은 `db/seed/demo.sql`, 점검은 `.venv\Scripts\python -m scripts.ingest.demo_check --demo-date 2026-12-23`.
- 검증 장면: 요청의 `trip_date`를 월요일(예: `2026-12-28`)로 보내면 이응노미술관(월요일 휴관)이 후보에서 빠진다.
  D2를 그 날짜로 검증하면 `CLOSED: 이응노미술관 … 휴무`로 실패한다 (demo_check 출력의 '검증' 칸).
- 촬영·리허설 날에 `demo_check`를 다시 돌려 확인일이 7일 안인지 본다. D1·D2 장소는 12/22에 다시 확인했고(우암사적공원 운영시간만 12/20) 제출일 12/27까지 7일 안이다. 12/28부터 우암사적공원이 7일을 넘는다.
- 성심당은 해마다 하루 사내 운동회로 쉬는데 날짜가 매년 달라 DB에 없다. 촬영 날 공식 안내를 한 번 본다.
- 요청 쪽: 코스 날짜는 요청의 `trip_date`가 정한다. 데모에서는 `trip_date`·`depart_after`·`return_by`를 `DEMO_DATE` 날짜로 보낸다 (아래 curl 예).
- 위치: 도착 확인은 계약상 위치(GEO) 말고 버튼(BUTTON)으로도 할 수 있다. 대전 근처가 아닌 심사위원은 버튼으로 진행한다 (여행 API는 B9).

## 처음 배포 순서 (태희 님이 할 일)

1. 이 PR이 main에 머지된 것을 확인한다 (`render.yaml`이 main에 있어야 한다).
2. https://dashboard.render.com 에 GitHub 계정으로 로그인하고, Render GitHub 앱에 `knightet/mystery-trip` 저장소 접근을 허락한다.
3. **New → Blueprint** → 저장소 `knightet/mystery-trip`, 브랜치 `main`을 고른다. Render가 `render.yaml`을 읽어 `mystery-trip-api` 서비스를 보여 준다.
4. 환경변수 칸에 값을 넣는다 (위 표. 최소 `DATABASE_URL`, 데모라면 `DEMO_DATE`). 값을 채팅·PR·노션에 붙여 넣지 않는다.
5. **Apply** (또는 Deploy Blueprint)를 누른다. 첫 빌드는 몇 분 걸린다. 서비스 화면의 **Logs**에서 `Application startup complete`를 확인한다.
6. 서비스 화면 위쪽의 주소(`https://....onrender.com`)를 복사해 아래 "배포 확인"을 돌린다.
7. 이 문서 맨 위 표의 `<배포 주소>`를 실제 주소로 고치는 작은 PR을 올린다 (B12 README에도 넘긴다).

## 배포 확인 (curl)

PowerShell에서는 `curl` 대신 `curl.exe`로 쓴다. `<배포 주소>`를 실제 주소로 바꾼다.

```bash
B=<배포 주소>
curl -s $B/health                       # {"status":"ok"}
curl -s -o /dev/null -w "%{http_code}\n" $B/docs   # 200 (로그인 없이 열림)
curl -s -X POST $B/api/v1/courses/generate \
  -H "Content-Type: application/json" \
  -d '{"male_count":1,"female_count":1,"budget_per_person":30000,"trip_date":"2026-12-23","depart_after":"2026-12-23T10:00:00+09:00","return_by":"2026-12-23T18:00:00+09:00","intensity":"RELAXED","reveal_mode":"FULL","seed":42}'
# → cards 3장. 잠든 서버를 깨운 첫 요청은 1분쯤 걸릴 수 있다
```

## 무료 플랜이 잠들 때

- Render 무료 웹 서비스는 **15분 동안 요청이 없으면 잠든다.** 다음 요청이 오면 깨어나는 데 **1분쯤** 걸린다.
  잠든 동안에는 첫 요청이 늦거나 앱에서 시간 초과가 날 수 있다.
- 깨우는 법: 데모·심사 직전에 브라우저나 curl로 `<배포 주소>/health`를 한 번 열고, `{"status":"ok"}`가 나오면 시작한다.
- 심사 기간 내내 깨어 있게 하려면 바깥 모니터링 서비스(예: 5분마다 `/health` 호출)를 쓸 수 있다.
  무료 플랜은 한 달 750시간이라 서비스 하나를 계속 켜 둬도 된다. 쓸지는 태희 님이 정한다 (팀 결정 사항 아님 → 쓰면 여기에 적는다).
- 무료 플랜은 Render가 아무 때나 다시 시작할 수 있고, 서버 디스크는 다시 시작하면 지워진다. 서버는 파일에 아무것도 저장하지 않으므로 괜찮다 (기록은 DB에만).

## 되돌리기

- 대시보드: 서비스 → **Deploys** → 되돌릴 성공 배포 옆 **Rollback** → **Rollback to this deploy**.
  - 되돌리면 자동 배포가 꺼진다. 고친 뒤 서비스 **Settings**에서 자동 배포를 다시 켠다.
  - 무료 플랜의 빌드 결과는 7일 뒤 사라진다 (지금 돌고 있는 것 빼고). 그보다 오래된 배포로는 못 돌아간다.
- 코드로: 문제 PR을 되돌리는 PR(`git revert`)을 올려 머지하면 CI 통과 뒤 자동으로 다시 배포된다.
- 환경변수 값을 잘못 넣었으면 Environment 탭에서 고치고 저장한다 (다시 배포된다).
