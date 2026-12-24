# API 계약 초안 v0 (contract_draft)

- 쓰는 곳: B2 (packages/contracts/openapi.yaml, examples/*.json, agent_io/), 태홍 님 가짜 API(C), 소영 님 파이프라인(A).
- 기준: 이태희 순서표 B2 (엔드포인트·필드), B9 (여행 진행), B9-1 (사진 제출, 조건부). 12/16 백엔드 설계 4장 예시는 옛 값(힌트형·지역 입력)이라 쓰지 않았다.
- 이 문서는 표와 JSON 예시만 있다. openapi.yaml과 pydantic 모델은 B2에서 Claude Code가 이 문서를 보고 만든다.
- 시각은 모두 ISO 8601 + "+09:00" (예: "2026-12-28T10:00:00+09:00"). 날짜만 쓰는 칸(trip_date)은 "YYYY-MM-DD" (KST 날짜).
- 금액은 원 단위 정수, 1인 기준.
- "12/20 결정 대기" = docs/decisions.md 결정 칸이 비어 있는 안건. "제안" = 노션에 근거가 없는 이 문서의 안.

## 1. 엔드포인트 (/api/v1)

| # | 메서드 | 경로 | 하는 일 | 근거 |
| --- | --- | --- | --- | --- |
| 1 | GET | /health | 서버 살아 있음 → {"status":"ok"} | B0, B2 |
| 2 | GET | /regions | v0 지역 5곳 (config/regions.json 내용) | B2 |
| 3 | POST | /courses/generate | 조건 → 후보 거르기 → LLM 조합 → 검증(최대 3회) → 카드 3장. 60초 넘으면 Error | B2, B7, B10 |
| 4 | POST | /trips | 카드 선택 → 여행 생성, share_code, 첫 단계만 OPEN | B2, B9 |
| 5 | GET | /trips/{code} | 여행 상태. 잠긴 단계는 숨김 | B2, B9 |
| 6 | POST | /trips/{code}/steps/{seq}/arrive | 도착 → 장소 이름·미션 공개 | B2, B9 |
| 7 | POST | /trips/{code}/steps/{seq}/mission | 미션 제출 또는 건너뛰기 → 도장, 다음 단계 OPEN | B2, B9 |
| 7-1 | POST | /trips/{code}/steps/{seq}/mission (multipart) | 7과 같은 경로에 사진(선택) 첨부. **조건부: 12/20 회의에서 사진 AI 판정을 v0로 정했을 때만 (안건 4)** | B9-1 |
| 8 | POST | /trips/{code}/advance | 다음 일정 앞당기기 (v0 선택 기능) | B2, B9 |
| 9 | GET | /trips/{code}/summary | 전체 공개. 모두 끝났거나 귀가 시각이 지난 뒤에만 | B2, B9 |

- /health 위치: B0은 "GET /health", B2는 /api/v1 아래에 둠. 기본안: 둘 다 같은 응답 (Render health check는 /health).
- v0에는 로그인이 없다. 여행은 share_code로만 접근한다.
- 모든 오류 응답은 Error 모양 (5장).

## 2. 요청·응답 모양

### 2-1. GenerateRequest (POST /courses/generate 요청)

| 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- |
| male_count | int (0 이상) | 예 | 남자 인원 |
| female_count | int (0 이상) | 예 | 여자 인원. male_count + female_count ≥ 1 |
| budget_per_person | int | 예 | 1인 예산(원) |
| trip_date | string (date) | 예 | 여행 날짜 "YYYY-MM-DD" (KST) |
| depart_after | string (date-time, +09:00) | 예 | 이 시각 이후 출발 |
| return_by | string (date-time, +09:00) | 예 | 이 시각까지 대전 도착. 막차와 비교해 이른 쪽을 귀가 기준으로 씀 |
| intensity | enum | 예 | "HARD" / "NORMAL" / "RELAXED" → 장소 5 / 4 / 3곳 (config/intensity.json) |
| reveal_mode | enum | 예 | "FULL" / "PARTIAL" / "RANDOM" (config/reveal_modes.json) |
| seed | int | 아니오 | 같은 조건에서 결과를 재현할 때 |
| redraw_of | uuid | 아니오 | 다시 뽑기 (12/24). 바로 앞 결과의 generation_id. 이미 보여 준 지역과 장소를 뒤로 미룬다 |
| lang | enum | 아니오 | "ko"(기본) / "en". tags·Mission.prompt·message를 이 언어 한 가지로 만든다 (12/20 점검 E7) |

- 지역(region)은 요청에 없다. list_candidates가 고른다 (spec.md 6장). 기본안(decisions.md "지역 고르기"): 한 번에 지역 1곳, 켜진 지역 중 seed로 고름, 환경변수 DEMO_REGION이 있으면 그 지역.
- 테마·카테고리는 받지 않는다 (9차 회의).

### 2-2. GenerateResponse

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| generation_id | string (uuid) | POST /trips에 다시 보냄 |
| reveal_mode | enum | 요청 값 그대로. 카드 3장 모두 이 규칙으로 숨김 |
| cards | CourseCard[3] | |
| attempts | int | 재조합 횟수 (1~3) |
| fallback | boolean | 3회 실패로 예시 코스로 대체했으면 true |

### 2-3. CourseCard

| 필드 | 타입 | FULL | PARTIAL | RANDOM | 설명 |
| --- | --- | --- | --- | --- | --- |
| index | int (0~2) | 있음 | 있음 | 있음 | POST /trips의 plan_index |
| title | string | 있음 | 있음 | 있음 | PARTIAL·RANDOM에서는 장소 이름이 드러나지 않게 (A가 만듦) |
| region | string | 있음 | 있음 | 있음 | RANDOM도 지역은 보여 줌 (spec.md 4장) |
| category_sequence | string[] | 키 없음 | 있음 | 키 없음 | 장소 순서대로 대표 카테고리 (places.categories[0]) |
| places | CardPlace[] | 있음 | 키 없음 | 키 없음 | [{seq, place_id, name, category, stay_min}] |
| cost | object | 있음 | 있음 | 있음 | {transit, admission, total, is_estimate}. total = transit + admission (카드 비용 = 대중교통 + 이용료). 식비는 카드에 없음 |
| duration_min | int | 있음 | 있음 | 있음 | 출발부터 대전 도착까지 |
| depart_terminal | string | 있음 | 있음 | 있음 | 출발 터미널·역 (예: "대전서남부터미널", 대전 코스는 "대전역" 등) |
| outbound_bus | object 또는 null | 있음 | 있음 | 있음 | {mode, from_terminal, to_terminal, depart_at, arrive_at, fare}. 대전 시내 코스는 null. PARTIAL·RANDOM도 탈 버스는 알려 줌 (예매해야 하므로) |
| outbound_rides[]·return_rides[]의 booking_sites | BookingSite[] (선택) | 있음 | 있음 | 있음 | 12/23: 가는 표와 돌아오는 표의 공식 예매처 {site_name, url, from_station, to_station, prefilled}. 여행(GET /trips)에도 같은 칸. `[]` = 창구에서 사는 표, 키 없음 = 미리 살 필요 없는 차 |
| return_time | string (date-time) 또는 null | 있음 | 있음 | 있음 | 귀가 교통 출발 시각 (시외 귀가 버스). 대전 시내 코스는 null |
| leave_last_place_by | string (date-time) | 있음 | 있음 | 있음 | 마지막 장소를 이 시각까지 떠나야 함 (귀가 기준 − 귀가 여유 30분 − 마지막 이동) |
| return_alert_at | string (date-time) | 있음 | 있음 | 있음 | 앱이 "이제 출발하세요" 알림을 띄우는 시각. 몇 분 앞서 알릴지는 rules.json 값 (12/20 결정 대기, 예시는 30분 앞) |
| booking_recommended | boolean | 있음 | 있음 | 있음 | **12/20 결정 대기** (점검표 2-3). 시외·고속·열차가 있으면 사전 예매 권장 |
| risk_flags | string[] | 있음 | 있음 | 있음 | 12/22: `"FEWER_STOPS"` = 현지 시간이 짧아 고른 강도보다 장소를 줄인 코스 (도착 가능 판정, apps/api/app/reachability.py). 해당 없으면 `[]`. "LONG_HEADWAY"(배차 60분 이상)는 아직 결정 대기 |
| transit_is_estimate | boolean | 있음 | 있음 | 있음 | **12/20 결정 대기** (점검표 2-3). 이동 시간이 거리 추정이면 true |

- "키 없음" = null이 아니라 JSON에 키 자체가 없다. 숨김은 serialize_card 한 곳에서만.
- cost.is_estimate: 귀가 요금을 가는 편 요금으로 채웠거나 시내 이동이 추정이면 true.

### 2-4. POST /trips

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| generation_id | string (uuid) | 요청 |
| plan_index | int (0~2) | 요청 |
| reveal_mode | enum | 요청 (B9). generate 때 값과 같아야 함 (다르면 Error, 제안) |
| share_code | string (8자리) | 응답 |
| trip | TripPublic | 응답 (GET /trips/{code}와 같은 모양) |

### 2-5. TripPublic (GET /trips/{code} 응답)

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| share_code | string | |
| trip_date | string (date) | |
| reveal_mode | enum | |
| region | string | |
| status | enum | "READY" / "IN_PROGRESS" / "FINISHED" (제안) |
| current_seq | int | 지금 진행 중인 단계 |
| steps | TripStepPublic[] | 모든 단계. 잠긴 단계는 seq·status만 |
| stamps | int | 받은 도장 수 |
| leave_last_place_by | string (date-time) | 모든 응답에 (B9) |
| return_alert_at | string (date-time) | 모든 응답에 (B9) |

### 2-6. TripStepPublic

| 필드 | 타입 | LOCKED | OPEN | ARRIVED / DONE / SKIPPED | 설명 |
| --- | --- | --- | --- | --- | --- |
| seq | int | 있음 | 있음 | 있음 | |
| status | enum | 있음 | 있음 | 있음 | "LOCKED" / "OPEN" / "ARRIVED" / "DONE" / "SKIPPED" (제안) |
| tags | string[] | 키 없음 | 있음 | 있음 | 키워드 태그. 장소·지역 이름 금지 |
| planned_arrive_at | string (date-time) | 키 없음 | 있음 | 있음 | 도착 예정 |
| move_hint | object | 키 없음 | **12/20 결정 대기 (안건 3)** | 키 없음 | 경로선(이름 뺀) / 좌표 / 버스·정류장 문구 중 결정대로. 결정 전에는 키를 만들지 않음 |
| name | string | 키 없음 | 키 없음 | 있음 | 장소 이름. 도착해야 공개 |
| lat, lng | number | 키 없음 | 키 없음 (안건 3에서 ②를 고르면 OPEN에 들어감) | 있음 | |
| alight_stop | string | 키 없음 | 키 없음 (안건 3 결정대로) | 있음 | 하차 정류장 |
| kakao_place_url | string 또는 null | 키 없음 | 키 없음 | 있음 | |
| photo_url | string 또는 null | 키 없음 | 키 없음 | 있음 | 장소 사진 주소 (12/23). 공공누리 제1유형, 앱은 "사진: 한국관광공사"를 함께 적는다 |
| missions | Mission[] | 키 없음 | 키 없음 | 있음 | 미션은 도착 판정을 통과해야 열림 (spec.md 10장) |
| mission_result | enum 또는 null | 키 없음 | 키 없음 | 있음 | "PASSED" / "FAILED" / "SKIPPED" |
| arrived_at | string (date-time) | 키 없음 | 키 없음 | 있음 | |

Mission: {mission_id (uuid), type ("사진"/"찾기"/"퀴즈"/"구매·체험"/"기록"/"게임"), prompt, skippable: true}

- 잠긴 단계에서 키를 빼는 일은 serialize_public_step 한 곳에서만 (B9).
- B9 완료 확인: 잠긴 단계 JSON에 name, lat, alight_stop 키가 없어야 한다.

### 2-7. arrive / mission / advance

| 요청 | 필드 | 설명 |
| --- | --- | --- |
| arrive | method | "BUTTON" (기본) / "GEO" |
| arrive | lat, lng | method="GEO"일 때만. 반경 100m 안인지만 보고 저장하지 않음 (B9) |
| mission (JSON) | mission_id | |
| mission (JSON) | action | "ANSWER" (퀴즈 등 답 제출) / "DONE" (사진·기록 미션 완료 표시, 사진 판정이 없을 때) / "SKIP" |
| mission (JSON) | answer | action="ANSWER"일 때. 공백·대소문자 무시 비교 |
| mission (multipart, 조건부) | photo | **B9-1, 안건 4가 "넣음"일 때만.** jpg·png, 5MB 이하. 메모리에서만 쓰고 판정 직후 버림 |
| advance | (본문 없음) | 지금 단계를 끝내고 다음 단계를 열고 남은 일정 시각을 다시 계산 |

| 응답 (mission) | 타입 | 설명 |
| --- | --- | --- |
| result | enum | "PASSED" / "FAILED" / "SKIPPED" |
| stamp | boolean | 도장 받았는지 |
| explanation | string 또는 null | 퀴즈 해설 |
| step | TripStepPublic | 이 단계 (DONE 또는 SKIPPED) |
| next_step | TripStepPublic 또는 null | 새로 OPEN된 다음 단계. 마지막이면 null |
| leave_last_place_by, return_alert_at | string (date-time) | |

- arrive 응답 = {step: TripStepPublic(ARRIVED), leave_last_place_by, return_alert_at} (제안).
- advance 응답 = TripPublic (제안).

### 2-8. Error

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| code | string | 아래 표 |
| message_ko | string | 화면용 한국어 |
| message_en | string | 화면용 영어 (앱 언어는 12/20 결정 대기, 안건 13) |
| request_id | string | 로그 찾기용 (B10, 제안) |

| code (제안) | HTTP | 언제 |
| --- | --- | --- |
| VALIDATION_ERROR | 422 | 요청 칸이 틀림 |
| TRIP_NOT_FOUND | 404 | share_code 없음 |
| STEP_LOCKED | 409 | 잠긴 단계에 arrive·mission |
| MISSION_NOT_FOUND | 404 | mission_id가 이 단계에 없음 |
| NO_COURSE | 422 | 조건에 맞는 코스도 예시 코스도 없음 |
| GENERATION_TIMEOUT | 504 | 코스 생성 60초 초과 (B10) |
| PHOTO_TOO_LARGE | 413 | B9-1 조건부 |
| PHOTO_JUDGE_FAILED | 502 | B9-1 조건부. "건너뛰기" 안내 |
| INTERNAL_ERROR | 500 | 그 밖 |

## 3. JSON 예시 (대전 D1 원도심 빵·골목)

예시에 쓴 사실:
- 코스: 노션 "임소영: 미스터리 코스 10개"의 D1 원도심 빵·골목. 원래 순서는 소제동 관사촌 카페거리(1시간) → 대동하늘공원·벽화마을(40분) → 성심당 본점(40분) → 대전 중앙시장(1시간) → 으능정이 문화의거리(30분). 대전역에서 걸어서 시작, 도보와 도시철도 1호선(대전역·중앙로역)으로 이동. 월요일 가능.
- 예시에는 📍 장소 풀에 있는 3곳만 썼다: 소제동 철도관사촌(솔랑시울길) [검증 완료], 성심당 본점 [검증 완료], 대전 중앙시장 [확인 필요]. 대동하늘공원·벽화마을은 장소 풀에 없고, 으능정이 문화의 거리는 재분류 DB의 '쇼핑·거리' 미등록 후보라 뺐다.
- 머무는 시간: 장소 풀 값 (소제동 60, 성심당 40, 중앙시장 60).
- 이용료: 장소 풀 '어른 요금' 모두 0.
- 도시철도 1,550원: 대전 도시철도 요금 (2024.01 인상 기준, D1 원문 "확인됨").
- 태그: 🏷 장소 테마 재분류 DB '세부 태그'. 실제 태그는 A6가 만든다.
- 미션 문구: 장소 풀 '미션 재료' 그대로.

자리값 (지어낸 값, 실제 값으로 바꿔야 함):
- 날짜·시각: trip_date 2026-12-28(월), 출발 10:00, 귀가 18:00, 이동 분(도보 15분 등)은 거리 추정 전 임의 값이다.
- id: 아래 표의 uuid와 share_code.
- 좌표: 장소 풀에 좌표가 없어(0곳) lat·lng가 필요한 곳은 null로 두었다. B4 뒤 실제 값으로 바꾼다.

| 자리값 id | 가리키는 것 |
| --- | --- |
| 00000000-0000-4000-8000-000000000101 | 소제동 철도관사촌(솔랑시울길) |
| 00000000-0000-4000-8000-000000000102 | 성심당 본점 |
| 00000000-0000-4000-8000-000000000103 | 대전 중앙시장 |
| 00000000-0000-4000-8000-000000000202 | 성심당 본점 미션 (사진) |
| 00000000-0000-4000-8000-000000000203 | 대전 중앙시장 미션 (사진) |
| 6f1d2c3a-0000-4000-8000-000000000001 | generation_id |
| K7QF2M9X | share_code |

### 3-1. 코스 만들기 요청

```json
{
  "male_count": 1,
  "female_count": 1,
  "budget_per_person": 30000,
  "trip_date": "2026-12-28",
  "depart_after": "2026-12-28T10:00:00+09:00",
  "return_by": "2026-12-28T18:00:00+09:00",
  "intensity": "RELAXED",
  "reveal_mode": "FULL",
  "seed": 42
}
```

### 3-2. 코스 만들기 응답 (카드 3장, 공개 방식별 1장씩 — 보기용 합본)

실제 응답은 요청의 reveal_mode 하나로 3장을 모두 같은 규칙으로 숨긴다. 아래는 세 방식의 모양을 한 번에 보이려고 카드 0 = FULL, 카드 1 = PARTIAL, 카드 2 = RANDOM으로 섞은 합본이다. examples/에는 방식마다 응답 파일을 따로 만든다 (generate_response_full.json / _partial.json / _random.json, 제안).

- 카드 1·2는 같은 D1 장소 3곳의 순서만 바꾼 자리값이다 (D1 밖 장소를 쓰지 않으려고). 비용·시각 숫자는 카드 0을 복사했다.
- 카드 0의 대전 중앙시장은 장소 풀에서 '확인 필요'라, 지금 데이터로 검증하면 실패한다 (4-3 ValidationResult 예시). 모양 확인용이다.

```json
{
  "generation_id": "6f1d2c3a-0000-4000-8000-000000000001",
  "reveal_mode": "FULL",
  "attempts": 1,
  "fallback": false,
  "cards": [
    {
      "index": 0,
      "title": "원도심 빵·골목",
      "region": "대전",
      "places": [
        { "seq": 1, "place_id": "00000000-0000-4000-8000-000000000101", "name": "소제동 철도관사촌(솔랑시울길)", "category": "역사·유산", "stay_min": 60 },
        { "seq": 2, "place_id": "00000000-0000-4000-8000-000000000102", "name": "성심당 본점", "category": "맛집·카페", "stay_min": 40 },
        { "seq": 3, "place_id": "00000000-0000-4000-8000-000000000103", "name": "대전 중앙시장", "category": "맛집·카페", "stay_min": 60 }
      ],
      "cost": { "transit": 1550, "admission": 0, "total": 1550, "is_estimate": true },
      "duration_min": 225,
      "depart_terminal": "대전역",
      "outbound_bus": null,
      "return_time": null,
      "leave_last_place_by": "2026-12-28T17:15:00+09:00",
      "return_alert_at": "2026-12-28T16:45:00+09:00",
      "booking_recommended": false,
      "risk_flags": [],
      "transit_is_estimate": true
    },
    {
      "index": 1,
      "title": "예시 제목 (PARTIAL)",
      "region": "대전",
      "category_sequence": ["맛집·카페", "역사·유산", "맛집·카페"],
      "cost": { "transit": 1550, "admission": 0, "total": 1550, "is_estimate": true },
      "duration_min": 225,
      "depart_terminal": "대전역",
      "outbound_bus": null,
      "return_time": null,
      "leave_last_place_by": "2026-12-28T17:15:00+09:00",
      "return_alert_at": "2026-12-28T16:45:00+09:00",
      "booking_recommended": false,
      "risk_flags": [],
      "transit_is_estimate": true
    },
    {
      "index": 2,
      "title": "예시 제목 (RANDOM)",
      "region": "대전",
      "cost": { "transit": 1550, "admission": 0, "total": 1550, "is_estimate": true },
      "duration_min": 225,
      "depart_terminal": "대전역",
      "outbound_bus": null,
      "return_time": null,
      "leave_last_place_by": "2026-12-28T17:15:00+09:00",
      "return_alert_at": "2026-12-28T16:45:00+09:00",
      "booking_recommended": false,
      "risk_flags": [],
      "transit_is_estimate": true
    }
  ]
}
```

- 카드 1(PARTIAL)에는 places 키가 없고, 카드 2(RANDOM)에는 places·category_sequence 키가 둘 다 없다.
- booking_recommended·risk_flags·transit_is_estimate는 12/20 결정 대기. 결정이 "빼기"면 세 키를 지운다.
- 시외 지역 카드라면 outbound_bus = {"mode": "시외버스", "from_terminal": …, "to_terminal": …, "depart_at": …, "arrive_at": …, "fare": …}, return_time = 귀가 버스 출발 시각이 들어간다. 값은 transit_routes seed에서만 (예: 부여 편도 9,600원, 부여 → 대전서남부 막차 20:30).

### 3-3. 여행 만들기 (POST /trips)

```json
{ "generation_id": "6f1d2c3a-0000-4000-8000-000000000001", "plan_index": 0, "reveal_mode": "FULL" }
```

응답은 `{ "share_code": "K7QF2M9X", "trip": … }`이고 trip은 3-4와 같은 모양이다.

### 3-4. 여행 상태 (GET /trips/K7QF2M9X) — 열린 단계 1개, 잠긴 단계 2개

```json
{
  "share_code": "K7QF2M9X",
  "trip_date": "2026-12-28",
  "reveal_mode": "FULL",
  "region": "대전",
  "status": "IN_PROGRESS",
  "current_seq": 1,
  "stamps": 0,
  "steps": [
    {
      "seq": 1,
      "status": "OPEN",
      "tags": ["근대 골목·건축", "포토스팟", "분위기 카페"],
      "planned_arrive_at": "2026-12-28T10:15:00+09:00"
    },
    { "seq": 2, "status": "LOCKED" },
    { "seq": 3, "status": "LOCKED" }
  ],
  "leave_last_place_by": "2026-12-28T17:15:00+09:00",
  "return_alert_at": "2026-12-28T16:45:00+09:00"
}
```

- 잠긴 단계(seq 2·3)에는 name, lat, lng, alight_stop, tags, missions 키가 없다.
- 열린 단계(seq 1)도 도착 전이라 name·lat·lng·alight_stop 키가 없다. move_hint는 12/20 결정 대기라 넣지 않았다.
- FULL 여행이라도 진행 화면의 숨김 규칙은 같다 (카드에서 이미 이름을 봤어도 응답 모양을 하나로 둠, 제안).

### 3-5. 도착 (POST /trips/K7QF2M9X/steps/2/arrive) — 참고용

1단계를 끝낸 뒤 2단계에 도착했을 때. 요청 `{ "method": "BUTTON" }`.

```json
{
  "step": {
    "seq": 2,
    "status": "ARRIVED",
    "tags": ["빵집·디저트", "노포"],
    "planned_arrive_at": "2026-12-28T11:35:00+09:00",
    "name": "성심당 본점",
    "lat": null,
    "lng": null,
    "alight_stop": "대흥동성당 정류장",
    "kakao_place_url": null,
    "missions": [
      {
        "mission_id": "00000000-0000-4000-8000-000000000202",
        "type": "사진",
        "prompt": "대표 메뉴 튀김소보로를 들고 본점 간판 앞에서 인증샷",
        "skippable": true
      }
    ],
    "mission_result": null,
    "arrived_at": "2026-12-28T11:38:00+09:00"
  },
  "leave_last_place_by": "2026-12-28T17:15:00+09:00",
  "return_alert_at": "2026-12-28T16:45:00+09:00"
}
```

- lat·lng는 좌표가 아직 없어서 null (B4 뒤 실제 값). kakao_place_url은 B4 전이라 null.
- alight_stop "대흥동성당 정류장"은 장소 풀 '가까운 정류장' 원문의 첫 정류장이다. 원도심 코스는 도시철도·도보라 하차 정류장이 꼭 맞지는 않다.

### 3-6. 미션 제출 (POST /trips/K7QF2M9X/steps/2/mission)

사진 판정이 없을 때(안건 4 결정 전 기본안): 사진 미션은 "DONE"으로 완료 표시.

```json
{ "mission_id": "00000000-0000-4000-8000-000000000202", "action": "DONE" }
```

건너뛰기:

```json
{ "mission_id": "00000000-0000-4000-8000-000000000202", "action": "SKIP" }
```

응답 ("DONE"일 때):

```json
{
  "result": "PASSED",
  "stamp": true,
  "explanation": null,
  "step": {
    "seq": 2,
    "status": "DONE",
    "tags": ["빵집·디저트", "노포"],
    "planned_arrive_at": "2026-12-28T11:35:00+09:00",
    "name": "성심당 본점",
    "lat": null,
    "lng": null,
    "alight_stop": "대흥동성당 정류장",
    "kakao_place_url": null,
    "missions": [
      {
        "mission_id": "00000000-0000-4000-8000-000000000202",
        "type": "사진",
        "prompt": "대표 메뉴 튀김소보로를 들고 본점 간판 앞에서 인증샷",
        "skippable": true
      }
    ],
    "mission_result": "PASSED",
    "arrived_at": "2026-12-28T11:38:00+09:00"
  },
  "next_step": {
    "seq": 3,
    "status": "OPEN",
    "tags": ["시장·길거리"],
    "planned_arrive_at": "2026-12-28T12:30:00+09:00"
  },
  "leave_last_place_by": "2026-12-28T17:15:00+09:00",
  "return_alert_at": "2026-12-28T16:45:00+09:00"
}
```

- "SKIP"이면 result "SKIPPED", stamp false (건너뛰어도 다음 태그는 열림).
- B9-1 (조건부): 같은 경로에 multipart로 mission_id·action·photo를 보내면 서버가 사진 판정 함수(소영 님 agent)를 부르고 결과만 남긴다. 응답 모양은 같다. 판정 실패·시간 초과는 Error(PHOTO_JUDGE_FAILED)로 "건너뛰기"를 안내한다. 사진이 처음 틀리면(FAILED) 단계가 ARRIVED로 남아 한 번 더 보낼 수 있고, 두 번째도 틀리면 DONE이 된다 (12/24).
- 소제동 미션 재료는 정답이 "42호 관사 (확인 필요)"라 퀴즈로 쓰지 않는다 (A6 규칙). 그래서 예시는 성심당 사진 미션으로 했다.

### 3-7. 오류

```json
{
  "code": "GENERATION_TIMEOUT",
  "message_ko": "코스를 만드는 데 60초가 넘게 걸렸어요. 잠시 뒤 다시 시도해 주세요.",
  "message_en": "Building your course took more than 60 seconds. Please try again in a moment.",
  "request_id": "req_0000000001"
}
```

## 4. agent_io (서버 ↔ AI 파이프라인)

- 위치: packages/contracts/agent_io/ (pydantic 2). 서버(B5·B7)와 소영 님 파이프라인(A1·A2)이 이 모양만 쓴다.
- packages/contracts/pyproject.toml로 설치한다: `pip install -e packages/contracts` → `from agent_io import GenerateRequest, Candidate, ...`
- agent_io에 들어가는 모양: GenerateRequest(2-1과 같은 필드), Candidate, PlanDraft, ValidationResult, TravelLeg, PlanResult, StepMaterial (4-6).
- 파이프라인 진입점: apps/api/app/agent/pipeline.generate_courses(request: GenerateRequest, tools) (B7). tools는 아래 도구 3개를 가진 객체다.
- 월 12:00–12:30 계약 리뷰에서 소영 님이 확인한다. 아래 필드 중 Candidate·TravelLeg·timeline 항목의 세부 칸은 제안이다.

### 4-1. Candidate (list_candidates 결과 한 줄)

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| place_id | string (uuid) | LLM은 이 id만 PlanDraft에 쓸 수 있다 |
| name | string | LLM이 동선을 짤 때 봄. 사용자 응답에는 serialize에서만 노출 |
| region | string | |
| categories | string[] | 1~2개 (6개 중) |
| hidden_level | int (1~3) | 1 = 큰 관광지 |
| indoor | boolean | |
| local_shop | boolean | |
| stay_min | int | 기본 머무는 시간 |
| fee_adult | int | 이용료. 모르면 후보에서 빠지는지는 B7에서 결정 (제안: 0이 아니라 NULL이면 빼기) |
| lat, lng | number | 검증완료 장소만 후보라 값이 있어야 함 |
| open_windows | object[] | 그 날짜에 여는 구간 [{open_at, close_at, last_entry_at}] (date-time). 상시 개방이면 빈 배열 + always_open true |
| always_open | boolean | |
| score | number | 코드가 매긴 점수 (spec.md 6장, 일행 가중치 등) |
| tag_material | string 또는 null | 태그·미션용 재료 |

### 4-2. PlanDraft (LLM 조합 결과 한 안)

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| region | string | |
| title | string | 카드 제목 |
| stops | object[] | 순서대로 [{place_id, stay_min}]. 개수 = intensity 장소 수 (5/4/3) |

### 4-3. ValidationResult (validate_plan 결과)

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| passed | boolean | failures가 비면 true |
| failures | object[] | [{rule, place_id, message_ko, fix_hint}] |
| failures[].rule | enum | "CLOSED"(휴무) / "HOURS"(운영시간·입장 마감) / "RETURN"(귀가, 막차 30분 전) / "BUDGET"(예산) / "TRAVEL"(이동) / "POOL"(장소 풀 밖 또는 검증완료 아님) — B5 규칙 6개 (이름은 제안) |
| failures[].place_id | string 또는 null | 장소와 상관없는 실패(예산·귀가)는 null |
| failures[].message_ko | string | LLM에 그대로 넘길 한 문장: 무엇이, 왜, 어떻게 고치면 |
| failures[].fix_hint | enum | "REPLACE_PLACE" / "DROP_PLACE" / "REORDER" / "SHORTEN_STAY" / "START_EARLIER" (제안) |
| timeline | object[] | 일정표 (아래) |
| cost | object | {transit, admission, food_estimate, total, is_estimate}. 1인 기준. total = transit + admission + food_estimate (검증용. 카드에는 food_estimate가 안 보임) |
| leave_last_place_by | string (date-time) | |
| return_alert_at | string (date-time) | |

timeline 항목 (제안):

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| kind | enum | "MOVE" / "STAY" |
| place_id | string 또는 null | STAY일 때 |
| from_id, to_id | string 또는 null | MOVE일 때. place_id 또는 "terminal:대전역" 같은 터미널 키 |
| mode | string 또는 null | MOVE일 때 "도보" / "도시철도" / "시내버스" / "시외버스" … |
| start_at, end_at | string (date-time) | |
| is_estimate | boolean | 거리 추정이면 true |

- 안건 6 결정(12/21): 예산 = 대중교통 + 이용료만. 식비 추정은 쓰지 않아 rules.json에서 food_estimate를 뺐고, cost.food_estimate는 항상 0이다. 맛집·카페의 이용료 빈칸은 서버가 0원으로 내려준다.

### 4-4. 도구 3개

| 도구 | 입력 | 출력 | 누가 만드나 |
| --- | --- | --- | --- |
| list_candidates(request) | request: GenerateRequest | Candidate[] (한 지역) | B7 (그날 여는 검증완료 장소만) |
| get_travel(from_id, to_id, depart_at) | from_id: string, to_id: string (place_id 또는 터미널 키), depart_at: string (date-time) | TravelLeg | B6 (거리 추정 기본, 데모 구간만 TMAP) |
| validate_plan(plan) | plan: PlanDraft | ValidationResult | B5 (순수 함수 validate(plan, data)를 감싼 것) |

TravelLeg (제안):

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| from_id, to_id | string | |
| mode | string | "도보" / "시내버스" / … |
| minutes | int | 대기 포함 |
| distance_m | int | 직선거리 × 1.3 (rules.json) |
| fare | int | 0이면 도보 |
| depart_at, arrive_at | string (date-time) | |
| provider | enum | "estimate" / "tmap" |
| is_estimate | boolean | provider가 estimate면 true |

- validate_plan은 plan 하나만 받는다. trip_date·예산·인원·return_by는 서버가 tools를 만들 때 요청에서 묶어 넣는다 (제안). 소영 님 쪽에서 따로 넘기지 않는다.
- list_candidates는 한 번 부를 때 한 지역을 고른다 (decisions.md "지역 고르기" 기본안).

### 4-6. PlanResult · StepMaterial (12/20 점검 D1·D2·D6에서 추가)

PlanResult (generate_courses 결과):

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| ok | boolean | 카드 3장을 다 맞췄으면 true |
| plans | PlanDraft[] | 통과한 코스 (ok=false면 통과한 것만, 0개일 수 있음) |
| checks | ValidationResult[] | 통과한 plans 각각의 검증 결과 (비용·timeline 포함) |
| failures | ValidationResult[] | 마지막 시도의 실패 이유 |
| attempts | int | 시도 횟수 (최대 rules.json max_retries) |

- ok=false이면 서버 B7이 모자란 장수만큼 예시 코스로 채우고 fallback=true로 표시한다. 파이프라인(A4)은 예시 코스를 다루지 않는다.

StepMaterial (make_tags_missions 입력, 서버 B9가 DB에서 채움):

| 필드 | 타입 | 설명 |
| --- | --- | --- |
| seq | int | 단계 순서 |
| place_id | string (uuid) | |
| categories | string[] | 장소 카테고리 (1~2개) |
| tag_material | string 또는 null | 노션 '힌트 재료'(태그 재료) |
| story | string 또는 null | 노션 '이야기' |
| missions | object[] | place_missions에서: type(계약 값), prompt_material, answer, answer_verified |

- 함수: apps/api/app/agent/tags.make_tags_missions(steps: list[StepMaterial], party, lang) → step마다 tags[], missions[] (계약 Mission 모양, lang 한 언어).
- 서버는 rules.json tags_timeout_sec 안에 부르고, 넘거나 실패하면 템플릿 태그·미션으로 대신한다.

### 4-5. agent_io 예시

Candidate (성심당 본점, 2026-12-28 기준):

```json
{
  "place_id": "00000000-0000-4000-8000-000000000102",
  "name": "성심당 본점",
  "region": "대전",
  "categories": ["맛집·카페"],
  "hidden_level": 1,
  "indoor": true,
  "local_shop": true,
  "stay_min": 40,
  "fee_adult": 0,
  "lat": null,
  "lng": null,
  "open_windows": [
    { "open_at": "2026-12-28T08:00:00+09:00", "close_at": "2026-12-28T22:00:00+09:00", "last_entry_at": null }
  ],
  "always_open": false,
  "score": 0.0,
  "tag_material": null
}
```

- lat·lng는 좌표 미입력이라 null. 실제 Candidate에서는 값이 있어야 한다 (검증완료 ⇒ 좌표). score는 자리값.

PlanDraft:

```json
{
  "region": "대전",
  "title": "원도심 빵·골목",
  "stops": [
    { "place_id": "00000000-0000-4000-8000-000000000101", "stay_min": 60 },
    { "place_id": "00000000-0000-4000-8000-000000000102", "stay_min": 40 },
    { "place_id": "00000000-0000-4000-8000-000000000103", "stay_min": 60 }
  ]
}
```

ValidationResult (대전 중앙시장이 '확인필요'라 실패):

```json
{
  "passed": false,
  "failures": [
    {
      "rule": "POOL",
      "place_id": "00000000-0000-4000-8000-000000000103",
      "message_ko": "대전 중앙시장은 장소 풀에서 아직 '확인필요' 상태라 코스에 넣을 수 없어요. 검증완료인 맛집·카페 장소로 바꾸세요.",
      "fix_hint": "REPLACE_PLACE"
    }
  ],
  "timeline": [
    { "kind": "MOVE", "place_id": null, "from_id": "terminal:대전역", "to_id": "00000000-0000-4000-8000-000000000101", "mode": "도보", "start_at": "2026-12-28T10:00:00+09:00", "end_at": "2026-12-28T10:15:00+09:00", "is_estimate": true },
    { "kind": "STAY", "place_id": "00000000-0000-4000-8000-000000000101", "from_id": null, "to_id": null, "mode": null, "start_at": "2026-12-28T10:15:00+09:00", "end_at": "2026-12-28T11:15:00+09:00", "is_estimate": false },
    { "kind": "MOVE", "place_id": null, "from_id": "00000000-0000-4000-8000-000000000101", "to_id": "00000000-0000-4000-8000-000000000102", "mode": "도시철도", "start_at": "2026-12-28T11:15:00+09:00", "end_at": "2026-12-28T11:35:00+09:00", "is_estimate": true },
    { "kind": "STAY", "place_id": "00000000-0000-4000-8000-000000000102", "from_id": null, "to_id": null, "mode": null, "start_at": "2026-12-28T11:35:00+09:00", "end_at": "2026-12-28T12:15:00+09:00", "is_estimate": false },
    { "kind": "MOVE", "place_id": null, "from_id": "00000000-0000-4000-8000-000000000102", "to_id": "00000000-0000-4000-8000-000000000103", "mode": "도보", "start_at": "2026-12-28T12:15:00+09:00", "end_at": "2026-12-28T12:30:00+09:00", "is_estimate": true },
    { "kind": "STAY", "place_id": "00000000-0000-4000-8000-000000000103", "from_id": null, "to_id": null, "mode": null, "start_at": "2026-12-28T12:30:00+09:00", "end_at": "2026-12-28T13:30:00+09:00", "is_estimate": false },
    { "kind": "MOVE", "place_id": null, "from_id": "00000000-0000-4000-8000-000000000103", "to_id": "terminal:대전역", "mode": "도보", "start_at": "2026-12-28T13:30:00+09:00", "end_at": "2026-12-28T13:45:00+09:00", "is_estimate": true }
  ],
  "cost": { "transit": 1550, "admission": 0, "food_estimate": 0, "total": 1550, "is_estimate": true },
  "leave_last_place_by": "2026-12-28T17:15:00+09:00",
  "return_alert_at": "2026-12-28T16:45:00+09:00"
}
```

- 이동 분(15·20·15분)과 mode는 자리값이다. B6 거리 추정으로 다시 계산한다.
- leave_last_place_by 17:15 = return_by 18:00 − 귀가 여유 30분 − 마지막 이동 15분. return_alert_at = 그 30분 앞 (rules.json 값 미정).
- 대전 시내 코스는 막차가 없어 return_by만 기준이다. 시외 지역은 막차(transit_routes)와 return_by 중 이른 쪽.

## 출처·충돌

출처 (노션, 읽기만 함, 12/20 조회):
- 이태희 할 일 순서표 B2·B5·B6·B7·B9·B9-1·B10 (12/20 06:14 수정본) — 모양의 기준
- 세팅 점검표 (12/20) 2-3 B2 추가 칸, 1장 안건 3·4
- 월요일 시작 전 준비 + 프롬프트 보완점 (12/20) 2장 (agent_io, rules.json 기본값)
- 임소영: 미스터리 코스 10개 (12/16) — D1 코스, 대전 시내 요금
- 📍 장소 풀 (소제동·성심당·중앙시장 행: 상태, 머무는 시간, 요금, 가까운 정류장, 미션 재료, 정답, 좌표)
- 🏷 장소 테마 재분류 (세 곳의 큰 테마·세부 태그, 으능정이 미등록 후보)
- docs/spec.md, docs/decisions.md, AGENTS.md (같은 저장소, 다른 작업자가 먼저 만든 것)

충돌·못 찾은 것:
- D1은 노션 🧭 예시 코스 DB에 없다. 그 DB의 대전 코스는 'PDF-10 과학도시 풀코스' 하나뿐이다. D1은 "임소영: 미스터리 코스 10개" 페이지와 "지역별 코스·장소 정리 (12/16)"에만 있다. B3가 🧭 예시 코스 CSV만 읽으면 D1이 들어가지 않는다.
- D1 5곳 중 장소 풀에 있는 건 3곳, 그중 검증완료는 2곳(소제동, 성심당)이다. 대전 중앙시장은 '확인 필요', 대동하늘공원·벽화마을은 장소 풀에 없음, 으능정이는 '쇼핑·거리' 미등록 후보(카테고리 확정 전). 지금 데이터로는 D1이 "검증완료 장소만" 규칙을 통과하지 못한다. 데모 코스(B11)를 D1로 하려면 중앙시장 확인 또는 다른 검증완료 장소가 필요하다.
- 좌표: 세 곳 모두 장소 풀 좌표가 비어 있다. examples·agent_io 예시의 lat·lng는 null 자리값이고, 스키마는 number라 B2 "examples가 스키마 검증 통과" 전에 B4 결과로 바꿔야 한다.
- 기획서 3-6 제안 "같은 카테고리는 연달아 두지 않는다": D1 원래 순서(성심당 → 중앙시장)가 맛집·카페 두 곳 연속이다. 카드 0은 원래 순서를 따랐다.
- 카테고리 개수: 소제동은 재분류 DB 큰 테마가 3개(역사·유산, 자연·풍경, 맛집·카페)인데 B1은 1~2개. 예시는 첫 값 '역사·유산'만 썼다.
- "3장, 공개 방식별 1장씩" 예시는 실제 응답 규칙(요청의 reveal_mode 하나)과 맞지 않아 합본으로 표시했다.
- B9-1 이름: 이태희 순서표는 B9-1 = 사진 미션 제출, docs/decisions.md 안건 3·4 표에는 "B9-1(앱 안 경로판)"과 "B9-1(사진 제출판)"이 같이 적혀 있다. 이 문서는 순서표를 따라 B9-1 = 사진 제출로 썼다.
- status 값(LOCKED/OPEN/ARRIVED/DONE/SKIPPED), Error code, fix_hint, rule 이름, TravelLeg, timeline 세부 칸은 노션에 정해진 값이 없어 제안이다.
- return_alert_at을 몇 분 앞에 둘지 근거를 못 찾았다 (spec.md: "터미널·역 도착 30분 전에 알림"과 "막차 30분 전"만 있음).
- 12/20 회의 결과는 노션에서 찾지 못했다. booking_recommended·risk_flags·transit_is_estimate, 사진 첨부, move_hint는 "12/20 결정 대기"로 남겼다.
