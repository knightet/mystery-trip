# 장소 최신화 설계 v0 (place_refresh_plan)

- 작성: 2026-12-20 16:40 KST, 이태희(B) 요청으로 정리. 표와 설명만 있다. SQL·스크립트는 2026-12-21 02:00 KST 이후 B1·B3·B4와 새 프롬프트(B-R)에서 만든다.
- 기준 문서: docs/schema_draft.md(테이블), docs/db_build_plan.md(구축 순서·지역 켜기 기준), docs/decisions.md(안건 2·11), docs/rules_defaults.md.
- "제안" = 이 문서에서 처음 낸 안. 리뷰(태희 + 1명)에서 확인한다. rules.json 키 추가는 계약 변경이라 3명 승인.

## 1. 지금 검증은 어떻게 되고 있나 (12/20 기준)

| 항목 | 지금 방식 |
| --- | --- |
| 원본 | 노션 📍 장소 풀. 12/21부터 DB가 원본 (decisions.md 안건 11 기본안) |
| 누가 | 사람이 직접 (이태희·민태홍·임소영). 자동 배치 없음 |
| 무엇을 보고 | TourAPI(ktriptips·koreacharts에 보이는 관광공사 데이터), 지자체 관광 사이트(충남관광 tour.chungnam.go.kr, 충북나드리 tour.chungbuk.go.kr, 대전관광, 공주·세종·청주·부여 시청), 시설 공식 홈페이지. 안 되면 전화 |
| 하지 않는 것 | 네이버·카카오·리뷰 사이트 크롤링. 카카오 데이터 저장 (place id·place_url만) |
| 검증 완료 기준 | 운영시간·휴무·출처가 모두 공식 출처에서 나옴. 출처끼리 다르면 짧게 여는 쪽(늦게 열고 일찍 닫는 쪽, 휴무가 많은 쪽)을 씀 |
| 기록하는 칸 | 상태, 정보 출처, 출처(URL), 마지막 확인일, 동절기 운영시간(원문 + 출처끼리 다른 점) |
| 다시 확인 주기 | 노션 '마지막 확인일' 칸 설명에 "7일 지나면 다시 확인"이라고만 적혀 있음. 지키게 하는 장치는 없음 |
| 좌표 | 0곳. TourAPI mapx·mapy 또는 직접 입력만 (B4) |

문제:
1. 7일 규칙을 아무도 세지 않는다. 검증 완료 76곳 중 45곳이 12/24(기능 동결일)까지 7일을 넘긴다 (2-3 표).
2. 확인 기록이 한 칸(마지막 확인일)뿐이라 무엇이 언제 바뀌었는지 남지 않는다.
3. TourAPI 값이 바뀌어도 알 방법이 없다.

## 2. v0 지역 5곳 (12/20 오후 노션 조회)

### 2-1. 지역 요약

| 지역 | 인구감소지역 (행안부 2026-10-20 재지정) | 대전에서 가는 법 (편도, 어른) | 귀가 막차 (지금 쓰는 값) |
| --- | --- | --- | --- |
| 대전 | 동구·중구·대덕구 인구활력+지역, 서구·유성구 지정 없음 | 시내버스 1,500원 · 도시철도 1,550원 | 시내 (막차 걱정 적음) |
| 공주 | 인구감소지역 | 유성복합 → 공주 시외버스 약 40분, 4,200원, 하루 49회 | 20:50 (동대전행, 보수적 값). 21:30은 행선지 확인 필요 |
| 세종 | 지정 없음 | 대전역 BRT B1 2,300원 / 반석역 BRT B2 1,700원 | 23:40 (안건 12 기본안, 가장 이른 값) |
| 부여 | 인구감소지역 | 대전서남부 → 부여 약 90분, 9,600원, 하루 16회 | 20:30 (서남부행) |
| 청주 | 지정 없음 | 대전복합 → 청주 약 56~66분, 5,200원, 하루 37회 | 22:00 (비공식) |

- 교통 값 출처: 최종 기획서 5-1, 세팅 해결본 E 3장. 공주 막차·부여 요금·청주 막차는 E 페이지에서 "다시 확인"으로 남아 있다.
- 귀가 여유 30분이라 부여는 20:00, 공주는 20:20까지 마지막 장소를 떠나야 한다.

### 2-2. 장소 상태

| 지역 | 장소 | 검증 완료 | 그중 식당·카페·시장 | 실내 | 큰 관광지(숨은 정도 1) | 덜 알려진 곳(2·3) | 숨은 정도 빈칸 | 월요일 휴무 | 월요일에도 여는 검증 완료 | 힌트 재료 빈칸 | 좌표 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 대전 | 21 | 17 | 3 | 9 | 4 | 11 | 2 | 6 | 11 | 12 | 0 |
| 공주 | 23 | 16 | 6 | 9 | 6 | 7 | 3 | 4 | 12 | 13 | 0 |
| 세종 | 19 | 11 | 3 | 5 | 5 | 6 | 0 | 2 | 9 | 9 | 0 |
| 부여 | 21 | 15 | 3 | 6 | 4 | 11 | 0 | 4 | 11 | 14 | 0 |
| 청주 | 22 | 17 | 5 | 11 | 4 | 12 | 1 | 11 | 6 | 15 | 0 |
| 합계 | 106 | 76 | 20 | 40 | 23 | 47 | 6 | 27 | 49 | 63 | 0 |

- 실내·숨은 정도·휴무·힌트 재료는 모두 검증 완료 장소 기준이다.
- 월요일 휴무는 노션 '휴무' 칸에 '월'이 있는 곳만 셌다. 운영시간 글에만 휴관 문구가 있는 곳은 빠져 있어서 실제로는 더 많을 수 있다 (B3 파서 뒤 다시 셈).
- 지역 켜기 기준(db_build_plan.md 5장)과 비교: 검증 완료 10곳·맛집 3곳·큰 관광지 1곳·덜 알려진 곳 3곳·실내 1곳은 5곳 모두 넘는다. 좌표 0곳이라 지금 그대로 DB에 넣으면 모두 꺼진다 (B4 필요).
- 요일까지 보면: 월요일에 여는 검증 완료가 세종 9곳, 청주 6곳이라 "10곳 이상" 기준을 월요일에는 못 넘는다. 날짜별로 켜기를 계산하자는 제안은 4-4.
- 숨은 정도 빈칸 6곳 중 4곳은 12/20 새로 넣은 식당이다 (공주 곰골식당·매향·하루카페&밤떡명가, 청주 백로식당).

### 2-3. 마지막 확인일 분포 (검증 완료 76곳)

| 마지막 확인일 | 대전 | 공주 | 세종 | 부여 | 청주 | 합계 | 7일이 지나는 날 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 12/16 | 4 | 1 | 3 | 0 | 1 | 9 | 12/23 |
| 12/17 | 10 | 5 | 5 | 7 | 9 | 36 | 12/24 (기능 동결일) |
| 12/18 | 1 | 4 | 0 | 5 | 2 | 12 | 12/25 |
| 12/20 | 2 | 6 | 3 | 3 | 5 | 19 | 12/27 |

- 12/24까지 45곳, 12/25까지 57곳이 7일을 넘긴다. 데모 영상 촬영(12/24 전후) 전에 한 번은 다시 확인해야 한다.

## 3. DB에 무엇을 저장하나 (schema_draft.md에 더할 것, 제안)

0001_init.sql이 아직 없으므로 B1에서 같이 만든다. 이미 머지됐으면 0002로.

### 3-1. places에 칸 추가

| column | type | null | note |
| --- | --- | --- | --- |
| tourapi_content_id | text | null | TourAPI contentid. 노션 '출처'가 ktriptips.com/kor/food/1796079, info.koreacharts.com/tour/1305113 꼴이면 끝 숫자가 contentid로 보인다 (B3에서 TourAPI detailCommon으로 맞는지 확인 후 저장) |
| tourapi_content_type | smallint | null | 12 관광지, 14 문화시설, 28 레포츠, 38 쇼핑, 39 음식점 등. 소개정보(detailIntro) 칸 이름이 타입마다 달라서 필요 |
| tourapi_modified_at | timestamptz | null | TourAPI modifiedtime. 바뀌었는지 비교용 |
| next_check_due | date | null | checked_at + rules.json recheck_after_days. 계산 칸 대신 뷰(3-4)로 해도 됨 |

- checked_at(이미 있음)은 "마지막으로 공식 출처와 맞춰 본 날"로 뜻을 고정한다. TourAPI 배치가 "바뀌지 않음"을 확인한 것도 포함한다.

### 3-2. place_checks (확인 기록, 새 테이블)

한 행 = 장소 하나를 한 번 확인한 기록. places.checked_at은 이 테이블의 마지막 값이다.

| column | type | null | note |
| --- | --- | --- | --- |
| id | uuid | not null | pk |
| place_id | uuid | not null | fk places on delete cascade |
| checked_at | timestamptz | not null | default now() |
| method | text | not null | check: 'tourapi','지자체','공식홈페이지','전화','현장' |
| source_url | text | null | 전화·현장이면 NULL 가능 |
| checker | text | null | '이태희','민태홍','임소영','batch' |
| result | text | not null | check: '같음','바뀜','휴업·폐업','확인 못 함' |
| before | jsonb | null | 바뀌기 전 값 {hours_raw, closure_raw, fee_adult} |
| after | jsonb | null | 바뀐 뒤 값 (같은 모양) |
| note | text | null | |

- 카카오·네이버 값은 before·after에 넣지 않는다.

### 3-3. place_review_queue (사람이 볼 일, 새 테이블)

| column | type | null | note |
| --- | --- | --- | --- |
| id | uuid | not null | pk |
| place_id | uuid | not null | fk places on delete cascade |
| reason | text | not null | check: '확인일 지남','TourAPI 바뀜','TourAPI 비노출','출처끼리 다름','파싱 실패','사용자 신고' |
| detail | jsonb | null | 바뀐 칸, TourAPI 값 등 |
| created_at | timestamptz | not null | default now() |
| resolved_at | timestamptz | null | |
| resolved_by | text | null | |
| resolution | text | null | check: '반영','그대로','제외' |

- 같은 place_id·reason으로 안 끝난 행이 있으면 새로 만들지 않는다 (partial unique index, 제안).
- schema_draft.md 13장은 review_queue·ingest_runs를 v1로 뺐다. 7일 규칙을 개발 주간 안에 지키려면 v0에 두는 것을 제안한다 (리뷰에서 결정). 줄이려면 place_checks만 만들고 큐는 3-4 뷰로 대신할 수 있다.

### 3-4. 뷰 (읽기 전용)

| view | 하는 일 |
| --- | --- |
| place_freshness | 장소마다 days_since_check, due(확인일 지남), stale(차단 기준 넘김), open_review(안 끝난 큐 수) |
| region_coverage | 지역마다 db_build_plan.md 5장 기준을 셈. 셀 때 stale 장소는 검증 완료에서 뺌 |

### 3-5. rules.json 키 추가 (계약 변경, 3명 승인)

| 키 | 기본값 (제안) | 뜻 |
| --- | --- | --- |
| recheck_after_days | 7 | 노션 '마지막 확인일' 설명의 7일. 지나면 due, 큐에 올림 |
| stale_block_after_days | 14 | 지나면 코스에 쓰지 않음 (status는 그대로, 검증·후보 거르기에서만 뺌) |
| tourapi_daily_cap | 300 | 최신화 배치가 하루에 쓰는 TourAPI 호출 상한 (무료 한도 약 1,000건, 확인 필요) |

- 개발 주간(12/21~12/27)에는 14일을 넘는 장소가 없다 (가장 오래된 확인일 12/16 → 12/30). 그래서 이 주간에는 코스가 갑자기 줄지 않고, due 목록만 늘어난다.

## 4. 최신화 흐름

### 4-1. 한 번만: 노션 → DB (12/21, B3)

1. 노션 CSV 내보내기 (data/raw, 커밋 금지).
2. B3가 places·place_hours·closure_rules를 채우고, 장소마다 place_checks 1행을 만든다 (method = 노션 '정보 출처'에서 바꿈, checked_at = 노션 '마지막 확인일', checker = 노션 '조사자').
3. 출처 URL에서 tourapi_content_id 후보를 뽑는다.
4. 이 뒤로는 DB가 원본. 노션 장소 풀은 고치지 않는다 (고칠 거면 DB에도 같이 넣는다 — 둘이 갈라지지 않게 팀이 정함).

### 4-2. 매일: TourAPI 배치 (scripts/ingest/refresh_tourapi.py, B-R)

1. tourapi_content_id가 있는 장소만 본다 (식당·관광지 대부분).
2. 지역 코드별로 TourAPI 동기화 목록(areaBasedSyncList)을 불러 modifiedtime이 tourapi_modified_at보다 새 장소, showflag가 0(비노출)인 장소를 찾는다. 서비스 이름·파라미터는 API 문서로 확인 필요.
3. 바뀐 장소만 detailIntro를 부른다 (음식점이면 opentimefood·restdatefood, 관광지면 usetime·restdate 등).
4. 운영시간·휴무 원문이 DB의 raw_text와 같으면: place_checks에 '같음', places.checked_at = 오늘.
5. 다르면: place_checks에 '바뀜'(before·after), place_review_queue에 'TourAPI 바뀜'. **검증 완료 값을 자동으로 덮어쓰지 않는다.** 사람이 확인하고 반영한다.
6. 비노출이면 'TourAPI 비노출'로 큐에 올린다 (휴업·폐업 가능성).
7. 같은 호출에서 mapx·mapy가 나오므로 B4(좌표)와 같은 코드를 쓴다.

### 4-3. 매일: 확인일 지난 장소 목록 (scripts/ingest/due_report.py, B-R)

1. place_freshness에서 due인 장소를 지역·마지막 확인일 순으로 뽑는다. TourAPI로 확인된 장소는 빠진다.
2. 결과를 data/raw/rechecks_YYYYMMDD.csv로 낸다 (커밋 금지). 칸: place_id, 지역, 장소명, 출처, 지금 운영시간, 지금 휴무, 확인 방법, 확인 결과, 새 운영시간, 새 휴무, 확인자.
3. 사람이 공식 출처·전화로 확인하고 CSV를 채운다.
4. scripts/ingest/apply_rechecks.py가 CSV를 읽어 place_hours·closure_rules를 고치고 place_checks·checked_at을 남긴다. 바뀐 값은 큐에 '반영'으로 닫는다.

### 4-4. 지역 켜기 다시 계산 (제안)

- config/regions.json의 enabled는 사람이 정하는 스위치로 두고 (계약), 서버는 실행할 때 "enabled이고 region_coverage 기준을 넘는 지역"만 쓴다.
- 기준은 여행 날짜의 요일로 센다 (월요일이면 월요일 휴무 장소를 뺀 뒤 10곳·맛집 3곳). 지금 숫자로는 세종·청주가 월요일에 빠진다.

### 4-5. 언제 돌리나

| 방식 | 장점 | 문제 |
| --- | --- | --- |
| 사람이 하루 한 번 실행 (09:00 체크인 때, 기본안) | 키가 서버 .env에만 있음. 바로 할 수 있음 | 잊을 수 있음 |
| Render Cron Job | 자동 | 요금·설정 확인 필요. 키는 Render 대시보드에만 두면 규칙에 맞음 |
| GitHub Actions 예약 실행 | 무료 | DATABASE_URL·TourAPI 키를 GitHub에 넣어야 해서 AGENTS.md 비밀값 규칙("서버 .env, Render 대시보드에만")과 부딪힘 → 쓰지 않음 |

- 개발 주간은 사람이 실행으로 시작하고, 데모 뒤 v1에서 Render Cron으로 옮기는 것을 제안한다.

### 4-6. 대회 전 로컬 판 (12/20, 만들어 둠)

- `db/prework_sqlite/` — 이 문서 3장 테이블·뷰와 4-1·4-3·4-4 흐름을 SQLite로 미리 만든 것. 사용법은 그 폴더 README.md.
- 대회 전 준비물로 README에 적는다. 12/21 이후 Supabase 판은 이 코드를 복사하지 않고 새로 쓴다.
- 이 판으로 다시 센 값: 12/24 기준 확인일 지남 45곳(검증 완료 장소), 12/22(화) 부여 맛집 2곳(솔내음 화 휴무) → 기준 미달, 12/25 세종 9곳(공휴일 휴관 2곳) → 미달, 12/28(월) 세종 8곳·청주 6곳 → 미달.
- '7일 지나면'은 확인일 + 7일이 되는 날부터 due로 셌다 (2-3 표의 45곳과 맞춤).

## 5. 개발 주간 일정 (제안)

| 날짜 | 할 일 | 담당 |
| --- | --- | --- |
| 12/20 (02:00 전) | 이 문서 리뷰. 출처 URL에 contentid가 없는 검증 완료 장소 목록 뽑기 (노션 조회만) | 태희 |
| 12/21 | B1에 3장 칸·테이블 포함. B3에서 place_checks 첫 행. rules.json 키 추가 PR([contract]) | 태희, 3명 승인 |
| 12/22 | B4(좌표) + 4-2 TourAPI 배치 첫 실행. 12/16 확인 장소 9곳 수동 재확인 | 태희 |
| 12/23 | due_report 첫 실행 → 12/17 확인 장소 36곳 재확인 (데모 지역 대전 먼저). 전화는 태홍 | 태희, 태홍 |
| 12/24 | 데모 코스(D1) 장소는 촬영 당일 다시 확인 (sample_strings.md "7일 이내 재확인") | 태희 |

## 6. 규칙

- 크롤링 금지 (네이버·카카오·리뷰 사이트). 최신화는 TourAPI, 지자체·공식 페이지, 전화, 현장만.
- 카카오 응답은 저장하지 않는다. place_checks.before·after에도 넣지 않는다.
- 공공데이터는 source_url과 checked_at을 같이 저장한다.
- 배치는 검증 완료 값을 자동으로 바꾸지 않는다. 바뀐 값은 큐 → 사람 확인 → 반영.
- 키(TourAPI, DATABASE_URL)는 서버 .env와 Render 대시보드에만 둔다.

## 출처·충돌

출처:
- 노션 📍 장소 풀 v0 5개 지역 행 (12/20 오후 SQL 조회, 읽기만 함)
- 노션 Mystery Trip 최종 기획서 (12/18) 5-1·5-2, 세팅 해결본 E (12/20)
- 행정안전부 인구감소지역 재지정 (2026-10-20) — 12/18 재분류 DB 작업 때 확인한 값
- docs/schema_draft.md, docs/db_build_plan.md, docs/decisions.md, docs/rules_defaults.md, docs/sample_strings.md

충돌·확인 필요:
- schema_draft.md 13장은 review_queue·ingest_runs를 v1로 뺐다. 이 문서는 place_review_queue를 v0로 제안한다 → B1 리뷰에서 결정.
- TourAPI 동기화 목록 서비스 이름·파라미터, detailIntro 칸 이름, 하루 한도는 API 문서로 다시 확인해야 한다.
- 출처 URL 끝 숫자가 TourAPI contentid라는 것은 추정이다 (B3에서 detailCommon으로 확인).
- Render Cron Job 요금은 확인하지 않았다.
- 공주 막차(20:50 / 21:30), 부여 요금, 청주 막차는 E 페이지에서 "다시 확인"으로 남아 있다.
