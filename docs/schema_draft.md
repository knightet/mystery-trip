# DB 스키마 초안 v0 (schema_draft)

- 쓰는 곳: B1 (db/migrations/0001_init.sql), B3 (노션 가져오기), B5·B7·B9 (읽기).
- 기준: 이태희 순서표 B1 프롬프트(12/20 보강판). 칸 이름 아이디어만 12/16 "백엔드 설계" SQL 초안에서 가져왔다 (옛 카테고리·옛 reveal_mode 값은 쓰지 않음).
- 이 문서는 표와 설명만 있다. SQL은 B1에서 Claude Code가 이 표를 보고 만든다.
- "12/20 결정 대기" = 12/20 회의 결정이 docs/decisions.md에 적히기 전까지 정하지 말 것. 결정이 빈칸이면 표의 "기본안"으로 만들고 PR 설명에 적는다.
- "제안" = 노션에 근거가 없는, 이 문서에서 처음 낸 안. 리뷰(태희 + 1명)에서 확인한다.

## 0. 공통 규칙

| 항목 | 규칙 |
| --- | --- |
| DB | Supabase PostgreSQL. 접근은 psycopg 3 + DATABASE_URL만 |
| 마이그레이션 | db/migrations/0001_init.sql 하나. 두 번 적용해도 안 깨지게 if not exists |
| id | uuid primary key default gen_random_uuid() (holidays만 date가 키) |
| 시각 | timestamptz. 저장·비교는 Asia/Seoul 기준으로 해석한다. API로 낼 때는 +09:00 붙은 ISO 8601 |
| 시각(하루 안) | time (운영시간 등). 자정을 넘는 막차는 time + "다음 날" 표시 칸 |
| 요일 숫자 | 1=월 … 7=일 (ISO). 모든 테이블에서 같음 |
| 금액 | int, 원 단위. NULL = 모름, 0 = 무료 |
| RLS | 모든 테이블 enable row level security. 정책(policy)은 하나도 만들지 않는다. 서버만 service role로 접근 (anon 키로는 아무것도 못 읽음) |
| 카카오 | kakao_place_id, kakao_place_url만. 카카오 좌표·이름·길찾기 결과 칸은 만들지 않는다 |
| 좌표 | TourAPI(mapx = 경도 → lng, mapy = 위도 → lat) 또는 직접 입력만 |
| created_at / updated_at | 사람이 고치는 테이블(places, place_hours, closure_rules, place_missions, transit_routes, example_courses)에 둘 다. 기본값 now() |

## 1. places (장소 풀)

| table | column | type | null | note |
| --- | --- | --- | --- | --- |
| places | id | uuid | not null | pk |
| places | name | text | not null | 노션 '장소명' 그대로 (예: "소제동 철도관사촌(솔랑시울길)") |
| places | region | text | not null | check: '대전','공주','세종','부여','청주' (config/regions.json과 같은 값) |
| places | address | text | null | 노션 장소 풀에 주소 칸이 없다. B3 upsert 키 문제는 아래 1-2 |
| places | categories | text[] | not null | 1~2개. 값은 '역사·유산','전시·예술','자연·풍경','쉼·힐링','액티비티','맛집·카페'. '쇼핑·거리'는 12/20 결정 대기 (안건 5). 첫 번째 값이 대표 카테고리 (PARTIAL 카드의 category_sequence에 씀, 제안) |
| places | hidden_level | smallint | null | 1 = 큰 관광지(노션 '1 앵커(유명)'), 2 = '2 덜 알려짐', 3 = '3 숨은 명소'. B1의 "큰 관광지/덜 알려진 곳"은 1 vs 2·3으로 읽는다 |
| places | indoor | boolean | not null | default false. 노션 '실내' |
| places | local_shop | boolean | not null | default false. 노션 '로컬 가게' (프랜차이즈 아닌 지역 가게·시장) |
| places | stay_min | int | null | 머무는 시간(분). 노션 '머무는 시간(분)' |
| places | fee_adult | int | null | 어른 이용료. NULL = 모름, 0 = 무료. 노션 '어른 요금' |
| places | lat | numeric(9,6) | null | 위도. TourAPI mapy 또는 직접 입력 |
| places | lng | numeric(9,6) | null | 경도. TourAPI mapx 또는 직접 입력 |
| places | coord_source | text | null | check: 'tourapi','manual'. lat이 있으면 not null (제안) |
| places | nearest_stop | text | null | 노션 '가까운 정류장' 원문 |
| places | tag_material | text | null | 태그 재료. 노션 칸 이름은 옛 이름 '힌트 재료' |
| places | story | text | null | 노션 '이야기' |
| places | kakao_place_id | text | null | B4가 채움 |
| places | kakao_place_url | text | null | B4가 채움. 노션 '지도 링크'는 카카오·네이버가 섞여 있어 그대로 옮기지 않는다 |
| places | open_all_year | boolean | null | 연중무휴 표시. 아래 3장 참고. true = 원문에 '연중무휴'가 적힘, false = 휴무 규칙이 있음, NULL = 모름 |
| places | status | text | not null | default '조사중'. check: '검증완료','확인필요','조사중','제외' |
| places | notion_status | text | null | 노션 '상태'를 띄어쓰기 없이 바꾼 값 ('검증완료','확인필요','조사중'). status와 같은 값 집합. 아래 1-1 때문에 둠 (12/20 점검 R5) |
| places | confidence | text | null | check: '공식','업체','직접확인','비공식' (제안). 노션 '정보 출처'에서 바꿈: TourAPI·지자체 홈페이지·공식 홈페이지 → '공식', 업체 플레이스 → '업체', 직접 확인 → '직접확인', 카카오맵·네이버 지도·비공식 → '비공식' |
| places | source_url | text | null | 노션 '출처' |
| places | checked_at | date | null | 노션 '마지막 확인일' |
| places | note | text | null | 파서가 못 담은 문구(부분 운영, 예외일 등) |
| places | created_at, updated_at | timestamptz | not null | default now() |

제약:
- check: status <> '검증완료' or (lat is not null and lng is not null) — B1 그대로.
- check: cardinality(categories) between 1 and 2.
- unique (name, region) — 기본안. 주소를 넣기로 하면 (name, region, address)로 바꾼다 (1-2).

### 1-1. 좌표 제약과 가져오기 순서가 부딪힘

- 12/20 오전 집계로 v0 5개 지역 장소 101곳 중 좌표가 있는 곳은 0곳이다 (세팅 점검표 3-3). 이번 조회에서도 소제동·성심당·중앙시장 모두 '좌표' 칸이 비어 있었다.
- 그런데 B3(노션 → DB)가 B4(좌표 채우기)보다 먼저 돈다. check 제약 때문에 노션 '검증 완료' 장소 58곳을 그대로 '검증완료'로 넣으면 실패한다.
- 기본안: B3는 노션 '검증 완료' 장소 중 좌표가 없는 것을 status='확인필요', notion_status='검증완료'로 넣는다 (노션 원문의 띄어쓰기는 B3가 없앤다). B4가 좌표를 채운 뒤 notion_status='검증완료'인 행만 status='검증완료'로 올린다.
- 다른 안: 좌표를 B3 전에 직접 입력 CSV(data/raw/coords_manual.csv)로 먼저 채운다.

### 1-2. upsert 키

- B3 프롬프트는 "(name, region, 주소) 기준 upsert"인데 노션 📍 장소 풀에는 주소 칸이 없다.
- 기본안: (name, region)으로 upsert. 이름이 같은 장소가 같은 지역에 두 번 나오면 B3가 멈추고 묻는다.

### 1-3. 노션 칸 → DB 칸 (B3용)

| 노션 📍 장소 풀 칸 | DB 칸 | 바꾸는 법 |
| --- | --- | --- |
| 장소명 | places.name | 그대로 |
| 지역 | places.region | v0 5곳만 가져옴 |
| 테마, 분류 | 쓰지 않음 | 카테고리는 🏷 장소 테마 재분류 CSV의 '큰 테마'만 씀 |
| 숨은 정도 | hidden_level | 앞 숫자 1·2·3 |
| 실내, 로컬 가게 | indoor, local_shop | 체크 = true |
| 머무는 시간(분), 어른 요금 | stay_min, fee_adult | 빈칸 = NULL |
| 좌표 | lat, lng | "위도, 경도" 형식이 아니면 넣지 않고 coords_review.csv |
| 가까운 정류장, 이야기, 힌트 재료 | nearest_stop, story, tag_material | 그대로 |
| 동절기 운영시간, 입장 마감 | place_hours | 파서. docs/sample_strings.md |
| 휴무 (선택 칸) + 운영시간 원문 속 휴관 문구 | closure_rules, places.open_all_year | 파서. 빈칸 = 모름(NULL) |
| 미션 재료, 정답 | place_missions | 정답에 "(확인 필요)"가 있으면 answer_verified=false |
| 상태 | status, notion_status | 둘 다 '검증 완료' → '검증완료', '확인 필요' → '확인필요', '조사중' → '조사중'. 좌표 없는 '검증 완료'는 status만 '확인필요'. 1-1 참고 |
| 정보 출처 | confidence | 위 표 |
| 출처, 마지막 확인일 | source_url, checked_at | 그대로 |
| 지도 링크 | 쓰지 않음 | 카카오 place_url은 B4가 새로 찾음 |
| 1인 예상 비용, 조사자, 포함 코스 | 쓰지 않음 | 필요하면 note |

## 2. place_hours (운영시간)

한 행 = 문을 여는 시간 구간 하나. 브레이크타임·휴게 시간은 따로 칸을 두지 않고 행을 나눈다 (예: 09:30~15:00 한 행, 17:00~20:00 한 행).

| table | column | type | null | note |
| --- | --- | --- | --- | --- |
| place_hours | id | uuid | not null | pk |
| place_hours | place_id | uuid | not null | fk places on delete cascade |
| place_hours | season | text | not null | check: '동절기','하절기','상시'. 노션 칸 이름이 '동절기 운영시간'이라, 원문에 계절 표시가 없으면 '동절기' |
| place_hours | months | smallint[] | null | 이 행이 쓰이는 달. 예: {11,12,1,2}. NULL = rules.json의 동절기 기본값(11~2월)을 따름. 장소 값이 있으면 장소 값이 우선 (예: 청남대는 {12,1}) |
| place_hours | weekdays | smallint[] | null | 이 행이 쓰이는 요일. NULL = 매일 |
| place_hours | includes_holidays | boolean | not null | default false. true = 공휴일에는 요일과 상관없이 이 행을 씀 (예: "토·일·공휴일 12:00~19:00") |
| place_hours | always_open | boolean | not null | default false. "상시 개방"이면 true, open_time·close_time은 NULL |
| place_hours | open_time | time | null | |
| place_hours | close_time | time | null | |
| place_hours | last_entry | time | null | 입장 마감·매표 마감·마지막 주문. 시각이 적혀 있을 때 |
| place_hours | last_entry_offset_min | int | null | "종료 30분 전"처럼 상대값일 때 30. last_entry와 둘 다 NULL이면 rules.json 기본값(닫는 시각 60분 전) |
| place_hours | area | text | null | 장소 안 일부 구역만 해당할 때 (예: '전시실', '어린이자료실'). NULL = 장소 전체 |
| place_hours | raw_text | text | null | 이 행을 만든 원문 |
| place_hours | note | text | null | "재료 소진 시 조기 마감" 같은 문구 |
| place_hours | source_url | text | null | |
| place_hours | checked_at | date | null | |
| place_hours | created_at, updated_at | timestamptz | not null | |

- check: always_open or (open_time is not null and close_time is not null).
- 같은 날짜에 여러 행이 맞으면: includes_holidays=true 행(공휴일일 때) → weekdays가 맞는 행 → weekdays NULL 행 순서로 쓴다 (제안).

## 3. closure_rules (휴무 규칙) + 연중무휴 표시

### 3-1. 연중무휴 표시 (places.open_all_year)

| 값 | 뜻 | 언제 |
| --- | --- | --- |
| true | 연중무휴 | 원문에 '연중무휴'라는 글자가 있을 때만 |
| false | 휴무 규칙 있음 | closure_rules 행이 1개 이상일 때 |
| NULL | 모름 | 휴무 칸이 비어 있고 원문에도 휴무 문구가 없을 때 |

- 휴무 칸이 비어 있다고 연중무휴로 읽지 않는다 (12/20 보완 7번). B5는 NULL을 "모름"으로 다룬다. 모름 장소를 코스에 넣을지는 rules.json에 둔다 (12/20 결정 대기, 안건 2와 같이).
- "상시 개방"만 적히고 '연중무휴'가 없으면 always_open=true, open_all_year=NULL.

### 3-2. closure_rules

| table | column | type | null | note |
| --- | --- | --- | --- | --- |
| closure_rules | id | uuid | not null | pk |
| closure_rules | place_id | uuid | not null | fk places on delete cascade |
| closure_rules | rule_type | text | not null | check: 'weekday','nth_weekday','month_days','fixed_date','holiday','after_holiday','named_holiday','date_range' |
| closure_rules | weekday | smallint | null | weekday·nth_weekday에서 필수. 1=월 |
| closure_rules | nth_week | smallint[] | null | nth_weekday에서 필수. 예: 둘째·넷째 월요일 → weekday 1, nth_week {2,4} |
| closure_rules | month | smallint | null | fixed_date에서 필수 (예: 1월 1일 → month 1, month_days {1}) |
| closure_rules | month_days | smallint[] | null | month_days·fixed_date에서 필수. 예: 매월 29~31일 → {29,30,31} |
| closure_rules | holiday_names | text[] | null | named_holiday에서 필수. holidays.holiday_key 값 (예: {'seollal','chuseok'}) |
| closure_rules | holiday_scope | text | null | named_holiday에서만. check: '당일','연휴'. NULL = 원문에 없음(모름) |
| closure_rules | except_weekdays | smallint[] | null | holiday에서만. 예: "일요일 뺀 공휴일" → {7} |
| closure_rules | start_date | date | null | date_range에서 필수 |
| closure_rules | end_date | date | null | date_range에서 필수. 하루짜리면 start_date와 같음 |
| closure_rules | shift_if_holiday | boolean | not null | default false. weekday에서 "월요일이 공휴일이면 다음 날(첫 평일) 휴관" → true |
| closure_rules | area | text | null | 구역만 쉬는 경우. NULL = 장소 전체 |
| closure_rules | raw_text | text | null | 원문 |
| closure_rules | note | text | null | |
| closure_rules | source_url | text | null | |
| closure_rules | checked_at | date | null | |
| closure_rules | created_at, updated_at | timestamptz | not null | |

| rule_type | 뜻 | 필요한 칸 | 원문 예 |
| --- | --- | --- | --- |
| weekday | 매주 그 요일 | weekday, shift_if_holiday | "매주 월요일 휴관" |
| nth_weekday | n째 주 그 요일 | weekday, nth_week | "둘째·넷째 월요일" |
| month_days | 매월 그 날짜 | month_days | "매달 29~31일 휴무" |
| fixed_date | 해마다 같은 날 | month, month_days | "1월 1일 휴관" |
| holiday | 공휴일 (holidays 테이블) | except_weekdays(선택) | "공휴일 휴무", "일요일 뺀 공휴일" |
| after_holiday | 공휴일 다음 날 | 없음 | "공휴일 다음날 휴관" |
| named_holiday | 설·추석 같은 이름 있는 명절 | holiday_names, holiday_scope | "설·추석 당일" |
| date_range | 정해진 기간 | start_date, end_date | "2026년 12월 휴관 14·25·28일" (하루씩 3행) |

- 노션 '휴무' 선택 칸 바꾸기: '월'~'일' → weekday 행. '명절·신정' → fixed_date(1월 1일) 1행 + named_holiday({'seollal','chuseok'}, scope NULL) 1행.
- 운영시간 원문에 휴관 문구가 있으면 원문을 따른다. 선택 칸과 원문이 다르면 원문 기준으로 넣고 parse_failures에 '칸끼리 다름'으로 남긴다 (sample_strings.md 규칙).
- PostGIS는 쓰지 않는 것이 기본안 (12/20 결정 대기, 안건 11). 거리는 Python에서 계산.

## 4. holidays (공휴일)

| table | column | type | null | note |
| --- | --- | --- | --- | --- |
| holidays | date | date | not null | pk |
| holidays | name | text | not null | 화면·로그용 이름 |
| holidays | holiday_key | text | not null | check: 'new_year','seollal','chuseok','christmas','other' (제안). named_holiday가 이 값으로 찾음 |
| holidays | is_substitute | boolean | not null | default false. 대체공휴일 |
| holidays | source | text | null | 'manual' (v0). 특일 API는 v1 |

seed (db/seed/holidays.sql, B1 범위 2026-12-01 ~ 2027-01-31):

| date | name | holiday_key |
| --- | --- | --- |
| 2026-12-25 | 기독탄신일(성탄절) | christmas |
| 2027-01-01 | 1월 1일(신정) | new_year |

- 설·추석 날짜는 이 범위 밖이라 넣지 않는다. holidays에 설·추석 행이 없으면 named_holiday 규칙은 그날 걸리지 않는다 (12~1월 데모 범위에서는 문제 없음).
- 12/31은 공휴일이 아니다. B11의 "12/31 휴무" 확인은 장소별 휴무 규칙으로 본다.

## 5. place_missions (미션 재료)

| table | column | type | null | note |
| --- | --- | --- | --- | --- |
| place_missions | id | uuid | not null | pk |
| place_missions | place_id | uuid | not null | fk places on delete cascade |
| place_missions | mission_type | text | not null | check: '사진','찾기','퀴즈','구매·체험','기록','게임' (기획서 4-4) |
| place_missions | prompt | text | not null | 노션 '미션 재료' |
| place_missions | accepted_answers | text[] | null | 퀴즈만. 노션 '정답' |
| place_missions | answer_verified | boolean | not null | default false. 정답에 "(확인 필요)"가 있으면 false. false인 퀴즈는 A6가 쓰지 않음 |
| place_missions | photo_check_question | text | null | 사진 AI 판정 질문 ("이 사진에 ○○가 나오는가"). 12/20 결정 대기 (안건 4). v1로 가면 칸은 두고 비워 둠 |
| place_missions | min_party | smallint | null | 게임 미션 최소 인원 (예: 2) |
| place_missions | source_url | text | null | 정답 있는 퀴즈는 not null (제안, 12/16 설계 7장 8번) |
| place_missions | checked_at | date | null | |
| place_missions | created_at, updated_at | timestamptz | not null | |

## 6. transit_routes (대전 ↔ 지역 교통)

한 행 = 한 방향 한 구간. 가는 편과 오는 편은 각각 행을 만든다 (노션 🚌 교통편의 '방향' 칸과 같음).

| table | column | type | null | note |
| --- | --- | --- | --- | --- |
| transit_routes | id | uuid | not null | pk |
| transit_routes | region | text | not null | v0 5곳 |
| transit_routes | direction | text | not null | check: '가는 편','오는 편' |
| transit_routes | mode | text | not null | check: '시외버스','고속버스','KTX·열차','시내·광역버스','BRT','도시철도' ('도시철도'는 대전 시내용, 제안) |
| transit_routes | from_terminal | text | not null | 예: '대전서남부터미널' |
| transit_routes | to_terminal | text | not null | 예: '부여시외버스터미널' |
| transit_routes | minutes | int | null | 소요 시간(분) |
| transit_routes | fare | int | null | 어른 편도 요금 |
| transit_routes | fare_is_estimate | boolean | not null | default false. 오는 편 요금을 가는 편 값으로 채운 경우 true (12/20 E 페이지 안) |
| transit_routes | first_departure | time | null | 첫차 |
| transit_routes | last_departure | time | null | 막차 |
| transit_routes | last_departure_next_day | boolean | not null | default false. 자정 넘는 막차 (예: 오송역 B2 24:35 → 00:35 + true) |
| transit_routes | daily_count | int | null | 하루 횟수 |
| transit_routes | departures | jsonb | null | 실제 시각표 (0004). `[{"at":"09:28","min":32,"fare":2900,"kind":"무궁화","days":"토"}]`. days가 없으면 매일, min·fare가 없으면 이 행의 값. null이면 시각표를 모르는 노선. 값은 `db/seed/transit_timetable.json`에서 넣는다 |
| transit_routes | headway_note | text | null | 노션 '배차 간격' 원문 |
| transit_routes | booking_recommended | boolean | not null | default false. 노션 '예매 필요' |
| transit_routes | booking_note | text | null | 예매처, 승차권에 목적지가 찍히는지 등 |
| transit_routes | source_url | text | null | |
| transit_routes | checked_at | date | null | |
| transit_routes | note | text | null | |
| transit_routes | created_at, updated_at | timestamptz | not null | |

- unique (region, direction, mode, from_terminal, to_terminal).
- 세종 막차 값(23:40 / 23:45 / 24:35)은 12/20 결정 대기 (안건 12). 공주는 유성복합 4,200원·21:30 행 추가와 막차 20:50/21:30이 확인 필요 (점검표 3-4, spec.md 15장).
- 대전 시내(시내버스 1,500원, 도시철도 1,550원)는 행이 없다. 기본안: config에 시내 기본값으로 둔다 (점검표 3-4). 이 테이블에 넣을지는 B1 리뷰에서 정한다.

## 7. example_courses (예시 코스)

| table | column | type | null | note |
| --- | --- | --- | --- | --- |
| example_courses | id | uuid | not null | pk |
| example_courses | code | text | not null | unique. 예: 'D1', 'D2', 'PDF-10' |
| example_courses | title | text | not null | 예: '원도심 빵·골목' |
| example_courses | region | text | not null | |
| example_courses | author | text | null | |
| example_courses | stops | jsonb | not null | [{seq, place_id, stay_min}] — agent_io PlanDraft.stops와 같은 모양 |
| example_courses | depart_note | text | null | 노션 '출발 시각' 원문 |
| example_courses | return_note | text | null | 노션 '귀가 교통편' 원문 |
| example_courses | budget_per_person | int | null | |
| example_courses | party_size | int | null | |
| example_courses | last_validation | jsonb | null | 마지막 ValidationResult |
| example_courses | fallback_ready | boolean | not null | default false. 검증 통과 → 3회 실패 때 대체 코스로 쓸 수 있음 |
| example_courses | source_url | text | null | |
| example_courses | created_at, updated_at | timestamptz | not null | |

- 노션 🧭 예시 코스 DB에는 대전 코스가 'PDF-10 과학도시 풀코스' 1개뿐이다. D1·D2는 노션 "임소영: 미스터리 코스 10개" 페이지에만 있다 (출처·충돌 참고). B3는 D1·D2를 손으로 만든 CSV로 넣어야 한다.

## 8. generations (코스 생성 기록)

| table | column | type | null | note |
| --- | --- | --- | --- | --- |
| generations | id | uuid | not null | pk. API의 generation_id |
| generations | request | jsonb | not null | GenerateRequest 그대로 (conditions) |
| generations | region | text | null | list_candidates가 고른 지역 |
| generations | candidates | jsonb | null | Candidate 목록 (place_id만 저장해도 됨) |
| generations | plans | jsonb | null | PlanDraft 3개 |
| generations | checks | jsonb | null | 시도마다 ValidationResult |
| generations | attempts | int | not null | default 1. 재조합 횟수 (최대 3) |
| generations | fallback | boolean | not null | default false |
| generations | model | text | null | LLM_MODEL 값 |
| generations | prompt_version | text | null | |
| generations | seed | int | null | |
| generations | duration_ms | int | null | 제안 (60초 타임아웃 확인용) |
| generations | error_code | text | null | 실패하면 Error.code |
| generations | created_at | timestamptz | not null | default now() |

## 9. trips (여행 1회)

| table | column | type | null | note |
| --- | --- | --- | --- | --- |
| trips | id | uuid | not null | pk |
| trips | share_code | text | not null | unique. 추측하기 어려운 8자리 |
| trips | generation_id | uuid | not null | fk generations |
| trips | plan_index | smallint | not null | check 0~2 |
| trips | reveal_mode | text | not null | check: 'FULL','PARTIAL','RANDOM' |
| trips | trip_date | date | not null | |
| trips | male_count, female_count | smallint | not null | 요청에서 복사 |
| trips | status | text | not null | default 'READY'. check: 'READY','IN_PROGRESS','FINISHED' (제안) |
| trips | current_seq | int | not null | default 1 |
| trips | leave_last_place_by | timestamptz | null | |
| trips | return_alert_at | timestamptz | null | |
| trips | created_at | timestamptz | not null | |
| trips | finished_at | timestamptz | null | |

## 10. trip_steps (여행 단계)

위치·사진 칸은 두지 않는다. 도착 판정 좌표는 받아서 비교만 하고 버린다. 미션 사진은 판정 뒤 버린다.

| table | column | type | null | note |
| --- | --- | --- | --- | --- |
| trip_steps | id | uuid | not null | pk |
| trip_steps | trip_id | uuid | not null | fk trips on delete cascade |
| trip_steps | seq | int | not null | 1부터. unique (trip_id, seq) |
| trip_steps | place_id | uuid | not null | fk places |
| trip_steps | status | text | not null | default 'LOCKED'. check: 'LOCKED','OPEN','ARRIVED','DONE','SKIPPED' (제안, contract_draft.md와 같음) |
| trip_steps | planned_arrive_at | timestamptz | null | |
| trip_steps | planned_leave_at | timestamptz | null | |
| trip_steps | tags | text[] | not null | default '{}'. 만들 때 A6(없으면 place_missions·tag_material)로 채움 |
| trip_steps | missions | jsonb | not null | default '[]'. 만들 때 붙인 미션 [{mission_id, type, prompt, skippable}] |
| trip_steps | mission_result | text | null | check: 'PASSED','FAILED','SKIPPED' |
| trip_steps | stamp | boolean | not null | default false. 도장 |
| trip_steps | arrive_method | text | null | check: 'BUTTON','GEO' |
| trip_steps | opened_at | timestamptz | null | |
| trip_steps | arrived_at | timestamptz | null | |
| trip_steps | completed_at | timestamptz | null | |

- 12/16 초안의 move(jsonb, 내릴 곳 포함)·hint_ko·hint_en·photo_path·answer 칸은 넣지 않는다. 경로를 어떻게 줄지는 12/20 결정 대기 (안건 3). 어느 쪽이든 경로 결과는 저장하지 않는다 (카카오 저장 금지).

## 11. travel_cache (이동 시간 캐시)

| table | column | type | null | note |
| --- | --- | --- | --- | --- |
| travel_cache | id | uuid | not null | pk |
| travel_cache | provider | text | not null | check: 'tmap','team' (AGENTS.md: TMAP 결과와 팀 측정값만). 'kakao'는 절대 넣지 않음. ODsay 결과 보관은 약관 확인 전까지 넣지 않음 (12/20 결정 대기) |
| travel_cache | from_key | text | not null | place_id 또는 터미널 이름 (예: 'terminal:대전역') |
| travel_cache | to_key | text | not null | 같음 |
| travel_cache | mode | text | not null | '도보','대중교통' |
| travel_cache | minutes | int | not null | |
| travel_cache | fare | int | null | |
| travel_cache | distance_m | int | null | |
| travel_cache | fetched_at | timestamptz | not null | default now() |
| travel_cache | expires_at | timestamptz | null | TMAP은 fetched_at + 24시간 미만으로 not null. 팀 측정값('team')은 NULL 가능 (check: provider <> 'tmap' or expires_at is not null) |

- unique (provider, from_key, to_key, mode).
- 거리 추정값은 저장하지 않고 매번 계산한다.
- 만료된 행은 읽지 않는다. 지우는 작업은 B6에서 (scripts 또는 요청 때).

## 12. eval_runs (홀드아웃 측정)

| table | column | type | null | note |
| --- | --- | --- | --- | --- |
| eval_runs | id | uuid | not null | pk |
| eval_runs | run_at | timestamptz | not null | default now() |
| eval_runs | model | text | null | |
| eval_runs | prompt_version | text | null | |
| eval_runs | cases | jsonb | not null | 조건 목록과 케이스마다 "통과해야 하는지" 정답 (보완점 2-3) |
| eval_runs | passed | int | not null | |
| eval_runs | total | int | not null | |
| eval_runs | fail_reasons | jsonb | null | 규칙별 실패 수 |
| eval_runs | note | text | null | |

## 13. v0에서 만들지 않는 것

- regions 테이블: 지역 목록은 config/regions.json, 대전 ↔ 지역 교통은 transit_routes.
- themes·place_themes, stops·place_stops, bus_timetables, booking_providers: 점검표 3-2 "선택(v0 여유 시)".
- merchant_missions, tourapi_raw, source_snapshots, review_queue, ingest_runs: v1 또는 12/17 임시안.
- 동행·인원·강도·시간대·날씨·예약 칸(🏷 재분류 DB): 기획서 5-1 "팀 합의 뒤".

## 출처·충돌

출처 (노션, 읽기만 함, 12/20 조회):
- 이태희 할 일 순서표 B1·B3·B4·B9 (12/20 06:14 수정본) — 모양의 기준
- 세팅 점검표 (12/20) 3-2 테이블 안, 3-3 데이터 상태, 3-4 교통편
- 백엔드 설계 - API 명세 & DB 테이블 (12/16) — 칸 아이디어만 (closure_rules 아이디어는 7장 2번, confidence는 7장 1번)
- 📍 장소 풀 DB 스키마와 v0 5개 지역 행 (직접 조회)
- 🚌 교통편 DB 스키마 (직접 조회)
- 🏷 장소 테마 재분류 DB (대전 원도심 장소만 조회)
- docs/spec.md, docs/decisions.md (같은 폴더, 다른 작업자가 먼저 만든 것)

충돌·못 찾은 것:
- 좌표 0곳 vs check 제약: 1-1. B3·B4 순서 결정 필요.
- upsert 키 (name, region, 주소): 노션에 주소 칸 없음 → 1-2.
- 카테고리 1~2개 (B1) vs 재분류 DB: 소제동 철도관사촌은 큰 테마가 3개(역사·유산, 자연·풍경, 맛집·카페), 대전근현대사전시관은 2개. B3가 3개 이상인 행을 어떻게 줄일지 정해야 함 (앞 2개만 쓰기 / 사람이 고르기).
- '제외' 상태는 노션 장소 풀 선택지에 아직 없다 (B1이 새로 만듦).
- 노션 '테마' 칸은 아직 옛 6개(데이트 포함)다 (점검표 3-3). 카테고리는 재분류 DB에서만 가져온다.
- travel_cache에 ODsay를 넣어도 되는지 근거 없음 → 기본안은 TMAP만.
- trips·trip_steps의 status 값, confidence 값, holiday_key 값은 노션에 정해진 값이 없어 이 문서의 제안이다.
- 12/20 회의 결과는 노션에서 찾지 못했다 (decisions.md 결정 칸 빈칸). 안건 2·3·4·5·11·12에 걸린 곳은 "12/20 결정 대기"로 표시했다.
