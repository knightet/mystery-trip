# 운영시간·휴무 원문 예시와 기대 결과 (sample_strings)

- 쓰는 곳: B3 파서 (scripts/ingest/notion_import.py)와 그 pytest. "이 문서의 예시가 모두 기대 결과대로 나뉜다"가 B3 완료 확인이다.
- 원문: 노션 📍 장소 풀, v0 5개 지역(대전·공주·세종·부여·청주), 12/20 오후 조회. 원문은 한 글자도 고치지 않고 옮겼다.
- 결과 모양: docs/schema_draft.md의 place_hours, closure_rules, places.open_all_year.

## 1. 파서 규칙

### 1-1. 결과 세 가지

| 결과 | 뜻 | 하는 일 |
| --- | --- | --- |
| 파싱됨 | 원문을 모두 칸으로 옮김 | place_hours·closure_rules 행 넣기 |
| 부분 파싱 | 칸으로 옮긴 것 + 못 담은 문구가 있음 | 행은 넣고, 못 담은 문구를 places.note와 parse_failures.csv(partial=true)에 남김 |
| parse_failures로 보냄 | 믿을 만하게 나눌 수 없음 | 운영시간 행·휴무 행을 넣지 않음. parse_failures.csv(partial=false)에 남김. 사람이 고침 |

parse_failures.csv 칸 (제안): place_name, region, column(동절기 운영시간 / 입장 마감 / 휴무), raw, reason, partial

### 1-2. 빈칸·'확인 필요'

- 휴무 칸이 비어 있고 원문에 휴무 문구도 '연중무휴'도 없으면 open_all_year = null (모름). **빈칸은 연중무휴가 아니다.**
- open_all_year = true는 원문에 '연중무휴' 글자가 있을 때만.
- 운영시간 칸이 '확인 필요'로 시작하면 place_hours 없음(NULL). 상태는 이미 '확인 필요'라 parse_failures에는 남기지 않는다.
- 원문에 '출처 간 차이', '출처끼리 다름', '엇갈림', '점포별', '가게별', '확인 필요'가 들어 있으면 parse_failures로 보낸다 (시각을 고를 근거가 없음).

### 1-3. 운영시간

- 시각은 "HH:MM" (24시간). "~"로 여닫는 시각을 나눈다.
- 계절: "11~2월", "동절기(11~2월)" → season "동절기", months [11,12,1,2]. "3~10월" → season "하절기", months [3..10]. 계절 표시가 없으면 season "동절기", months 생략(= rules.json 기본 11~2월). 칸 이름이 '동절기 운영시간'이기 때문.
- 요일: "평일" = [1,2,3,4,5], "주말" = [6,7], "토" = [6], "화~일" = [2..7], "월~금" = [1..5]. 요일 표시가 없으면 weekdays 생략(= 매일).
- "토·일·공휴일" → weekdays [6,7] + includes_holidays true.
- 브레이크·휴게·준비시간은 행을 나눈다. 예: "09:30~20:00, 브레이크 15:00~17:00" → 09:30~15:00, 17:00~20:00 두 행.
- 구역 이름이 앞에 붙으면 area (예: "자료실 평일 …" → area "자료실").
- "상시 개방" → always_open true (open_time·close_time 없음), open_all_year true. 12/21 팀 결정(이태희): "상시 개방 = 언제나 엶". 괄호 밖에 '상시'가 있으면 구역·가게별 시각과 휴무 칸이 같이 있어도 장소 전체를 상시로 보고, 그 나머지는 넣지 않는다(부분 파싱으로 남김).
- "재료 소진 시 조기 마감", "정빙" 같은 문구는 note.

### 1-4. 입장 마감 칸

- 시각이 있으면 last_entry (예: "16:30 (종료 30분 전까지 매표·입장)" → "16:30").
- "종료 30분 전"처럼 상대값만 있으면 last_entry_offset_min 30.
- "주문 마감", "마지막 주문"도 last_entry로 넣는다.
- 요일별로 다르면 ("평일 14:30 / 토 15:30") 같은 요일 행에 나눠 넣는다.
- "(12~1월)"처럼 계절이 붙으면 그 계절 행에만.
- 입장 마감이 동절기 행에만 해당하는지 알 수 없을 때는 동절기 행에만 넣는다 (칸 이름 기준).

### 1-5. 휴무

- 원문에 휴관 문구가 있으면 원문을 따른다. 노션 '휴무' 선택 칸과 다르면 원문 기준으로 넣고 parse_failures에 reason "칸끼리 다름", partial=true.
- 원문에 휴관 문구가 없으면 선택 칸을 쓴다: '월'~'일' → weekday 행 / '명절·신정' → fixed_date(1월 1일) + named_holiday(['seollal','chuseok'], scope 없음).
- "월요일이 공휴일이면 다음 날", "공휴일이면 다음 첫 평일" → 그 weekday 행에 shift_if_holiday true.
- "공휴일 다음날" → after_holiday. "공휴일 휴무" → holiday. "일요일 뺀 공휴일" → holiday + except_weekdays [7].
- "둘째·넷째 월요일" → nth_weekday (weekday 1, nth_week [2,4]).
- "매달 29~31일" → month_days [29,30,31].
- "설·추석 당일" → named_holiday scope "당일". "연휴" → scope "연휴". 표시 없으면 scope 생략(모름).
- "2026년 12월 휴관 14·25·28일" → date_range 3행 (start_date = end_date).
- 장날(5일장 등)은 휴무가 아니다. 휴무 행을 만들지 않는다.

### 1-6. JSON 표기

- 아래 기대 결과에서 적지 않은 칸은 null 또는 기본값(includes_holidays false, always_open false, shift_if_holiday false)이다.
- 요일 숫자 1=월 … 7=일.

## 2. 예시 20개

| # | 지역 | 장소 | 상태 | 보는 점 | 결과 |
| --- | --- | --- | --- | --- | --- |
| 1 | 대전 | 성심당 본점 | 검증 완료 | 연중무휴 + 예외일 | 부분 파싱 |
| 2 | 대전 | 대전시민천문대 | 검증 완료 | 공휴일 다음 날, 구역 휴게, 명절 연휴 | 파싱됨 |
| 3 | 대전 | 이응노미술관 | 검증 완료 | 계절 두 개, 공휴일이면 다음 날 | 파싱됨 |
| 4 | 대전 | 클라이밍짐리드 (유성) | 검증 완료 | 휴무 빈칸, 토·일·공휴일 | 파싱됨 (휴무 모름) |
| 5 | 대전 | 한밭수목원 | 검증 완료 | 구역별 휴무, 출처 간 차이 | parse_failures |
| 6 | 공주 | 무령왕릉과 왕릉원 | 검증 완료 | "종료 30분 전", 휴무 칸만 | 파싱됨 |
| 7 | 공주 | 새이학가든 (공주국밥) | 검증 완료 | 브레이크, 화~일 | 파싱됨 |
| 8 | 공주 | 공주한옥마을 | 검증 완료 | 구역별, 휴무 칸이 체험관 기준 | parse_failures |
| 9 | 공주 | 산성시장 | 확인 필요 | '확인 필요', 휴무 빈칸 | NULL |
| 10 | 세종 | 국립세종도서관 | 검증 완료 | n째 주, 일요일 뺀 공휴일, 특정 날짜 | 파싱됨 |
| 11 | 세종 | 세종어린이천문대 | 확인 필요 | 매월 29~31일, 휴게 | 파싱됨 |
| 12 | 세종 | 조치원문화정원 | 확인 필요 | 휴게 두 번, 공휴일 휴무, 구역 예외 | 부분 파싱 |
| 13 | 세종 | 돈스 | 확인 필요 | 요일별 시간·주문 마감 | 파싱됨 |
| 14 | 부여 | 백제문화단지 | 검증 완료 | 원문과 휴무 칸이 다름 | 부분 파싱 |
| 15 | 부여 | 백마강 유람선(구드래나루터) | 검증 완료 | 출처끼리 다름, 휴무 빈칸 | parse_failures |
| 16 | 부여 | 부여 중앙시장 | 확인 필요 | 점포별, 장날 | parse_failures |
| 17 | 부여 | 국립부여박물관 | 검증 완료 | 부분 운영 기간, 휴무는 칸에만 | 부분 파싱 |
| 18 | 청주 | 청남대 | 검증 완료 | 동절기가 12~1월, 다음 첫 평일 | 파싱됨 |
| 19 | 청주 | 문의문화유산단지 (대청호) | 검증 완료 | 명절에 늦게 엶 | 부분 파싱 |
| 20 | 청주 | 청주 실내빙상장 | 검증 완료 | 평일·주말, 공휴일 휴무 | 파싱됨 |

### 1. 성심당 본점 (대전)

- 동절기 운영시간: `08:00~22:00, 연중무휴 (단, 해마다 하루 전 매장 휴무하는 사내 운동회 날이 있음 — 날짜는 매년 다름)`
- 입장 마감: (빈칸)
- 휴무: (빈칸)
- 결과: 부분 파싱. 운동회 날은 날짜를 몰라 규칙으로 못 만듦 → note + parse_failures(partial, reason "예외 휴무일 날짜 모름").

```json
{
  "open_all_year": true,
  "place_hours": [
    { "season": "동절기", "open_time": "08:00", "close_time": "22:00" }
  ],
  "closure_rules": []
}
```

### 2. 대전시민천문대 (대전)

- 동절기 운영시간: `14:00~22:00 (18:00~19:00 저녁 휴게, 전시실만), 무료·개인 예약 불필요. 휴관: 월요일·공휴일 다음날·명절·신정 연휴`
- 입장 마감: `21:50`
- 휴무: `월`, `명절·신정`
- 결과: 파싱됨. 휴게는 전시실만이라 장소 전체 행은 나누지 않고 area "전시실" 행을 따로 둔다.

```json
{
  "open_all_year": false,
  "place_hours": [
    { "season": "동절기", "open_time": "14:00", "close_time": "22:00", "last_entry": "21:50" },
    { "season": "동절기", "area": "전시실", "open_time": "14:00", "close_time": "18:00" },
    { "season": "동절기", "area": "전시실", "open_time": "19:00", "close_time": "22:00" }
  ],
  "closure_rules": [
    { "rule_type": "weekday", "weekday": 1 },
    { "rule_type": "after_holiday" },
    { "rule_type": "fixed_date", "month": 1, "month_days": [1] },
    { "rule_type": "named_holiday", "holiday_names": ["seollal", "chuseok"], "holiday_scope": "연휴" }
  ]
}
```

### 3. 이응노미술관 (대전)

- 동절기 운영시간: `11~2월 10:00~18:00 (3~10월 10:00~19:00). 월요일 휴관(공휴일이면 다음 날), 1월 1일·설·추석 휴관`
- 입장 마감: `17:30`
- 휴무: `월`, `명절·신정`
- 결과: 파싱됨. 입장 마감 17:30은 동절기 행에만 (하절기 행은 rules.json 기본값).

```json
{
  "open_all_year": false,
  "place_hours": [
    { "season": "동절기", "months": [11, 12, 1, 2], "open_time": "10:00", "close_time": "18:00", "last_entry": "17:30" },
    { "season": "하절기", "months": [3, 4, 5, 6, 7, 8, 9, 10], "open_time": "10:00", "close_time": "19:00" }
  ],
  "closure_rules": [
    { "rule_type": "weekday", "weekday": 1, "shift_if_holiday": true },
    { "rule_type": "fixed_date", "month": 1, "month_days": [1] },
    { "rule_type": "named_holiday", "holiday_names": ["seollal", "chuseok"] }
  ]
}
```

### 4. 클라이밍짐리드 (유성) (대전)

- 동절기 운영시간: `평일 09:00~22:30, 토·일·공휴일 12:00~19:00`
- 입장 마감: (빈칸)
- 휴무: (빈칸)
- 결과: 파싱됨. 휴무는 모름 (빈칸 ≠ 연중무휴).

```json
{
  "open_all_year": null,
  "place_hours": [
    { "season": "동절기", "weekdays": [1, 2, 3, 4, 5], "open_time": "09:00", "close_time": "22:30" },
    { "season": "동절기", "weekdays": [6, 7], "includes_holidays": true, "open_time": "12:00", "close_time": "19:00" }
  ],
  "closure_rules": []
}
```

### 5. 한밭수목원 (대전)

- 동절기 운영시간: `11~3월 동원·서원 07:00~19:00, 열대식물원 09:00~18:00. 동원·열대식물원 월요일 휴무, 서원 화요일 휴무(공휴일과 겹치면 개원한다는 안내 있음). 다른 안내는 10~3월 08:00~19:00 — 출처 간 차이`
- 입장 마감: `동원·서원 18:00 / 열대식물원 17:30`
- 휴무: `월`, `화`
- 결과: **parse_failures로 보냄.** reason "출처 간 차이 + 구역별 휴무". 휴무 칸(월·화)을 그대로 쓰면 장소 전체가 월·화 모두 쉬는 것으로 잘못 읽힌다.

```json
{ "open_all_year": null, "place_hours": [], "closure_rules": [] }
```

### 6. 무령왕릉과 왕릉원 (공주)

- 동절기 운영시간: `09:00~17:00 (11~2월)`
- 입장 마감: `종료 30분 전`
- 휴무: `명절·신정`
- 결과: 파싱됨. 원문에 휴관 문구가 없어 휴무 칸을 씀. 설·추석 당일/연휴는 칸에 없어 scope 생략.

```json
{
  "open_all_year": false,
  "place_hours": [
    { "season": "동절기", "months": [11, 12, 1, 2], "open_time": "09:00", "close_time": "17:00", "last_entry_offset_min": 30 }
  ],
  "closure_rules": [
    { "rule_type": "fixed_date", "month": 1, "month_days": [1] },
    { "rule_type": "named_holiday", "holiday_names": ["seollal", "chuseok"] }
  ]
}
```

### 7. 새이학가든 (공주국밥) (공주)

- 동절기 운영시간: `화~일 09:30~20:00, 브레이크 15:00~17:00, 재료 소진 시 조기 마감`
- 입장 마감: (빈칸)
- 휴무: `월`
- 결과: 파싱됨. 브레이크로 두 행. "재료 소진 시 조기 마감"은 note.

```json
{
  "open_all_year": false,
  "place_hours": [
    { "season": "동절기", "weekdays": [2, 3, 4, 5, 6, 7], "open_time": "09:30", "close_time": "15:00" },
    { "season": "동절기", "weekdays": [2, 3, 4, 5, 6, 7], "open_time": "17:00", "close_time": "20:00", "note": "재료 소진 시 조기 마감" }
  ],
  "closure_rules": [
    { "rule_type": "weekday", "weekday": 1 }
  ]
}
```

### 8. 공주한옥마을 (공주)

- 동절기 운영시간: `마을 산책은 상시. 체험관은 주말·공휴일 10:00~17:00, 평일은 10인 이상 단체 예약만 (동절기 운영 여부 미표기)`
- 입장 마감: (빈칸)
- 휴무: `월`, `화`, `수`, `목`, `금`
- 결과: **부분 파싱.** 12/21 팀 결정("상시 개방 = 언제나 엶")으로 마을을 상시로 넣는다. 체험관 시각과 휴무 칸(체험관 기준)은 넣지 않고 parse_failures에 부분 파싱으로 남긴다. (12/20 초안은 통째 실패로 두고 사람이 마을과 체험관을 나눠 넣는 안이었다.)

```json
{ "open_all_year": true, "place_hours": [ { "season": "동절기", "always_open": true } ], "closure_rules": [] }
```

### 9. 산성시장 (공주)

- 동절기 운영시간: `확인 필요`
- 입장 마감: (빈칸)
- 휴무: (빈칸)
- 결과: NULL. 상태가 이미 '확인 필요'라 parse_failures에 남기지 않는다.

```json
{ "open_all_year": null, "place_hours": [], "closure_rules": [] }
```

### 10. 국립세종도서관 (세종)

- 동절기 운영시간: `자료실 평일 09:00~21:00, 주말 09:00~18:00 (어린이자료실 09:00~18:00). 휴관: 둘째·넷째 월요일 + 일요일 뺀 공휴일. 2026년 12월 휴관 14·25·28일`
- 입장 마감: (빈칸)
- 휴무: `명절·신정`
- 결과: 파싱됨. 원문에 휴관 문구가 있어 원문을 따른다 (휴무 칸에는 '월'이 없지만 원문의 n째 주 월요일이 우선). 12/25는 공휴일 규칙과 겹치지만 원문대로 넣는다. 2026-12-28은 넷째 월요일과 겹친다.

```json
{
  "open_all_year": false,
  "place_hours": [
    { "season": "동절기", "area": "자료실", "weekdays": [1, 2, 3, 4, 5], "open_time": "09:00", "close_time": "21:00" },
    { "season": "동절기", "area": "자료실", "weekdays": [6, 7], "open_time": "09:00", "close_time": "18:00" },
    { "season": "동절기", "area": "어린이자료실", "open_time": "09:00", "close_time": "18:00" }
  ],
  "closure_rules": [
    { "rule_type": "nth_weekday", "weekday": 1, "nth_week": [2, 4] },
    { "rule_type": "holiday", "except_weekdays": [7] },
    { "rule_type": "date_range", "start_date": "2026-12-14", "end_date": "2026-12-14" },
    { "rule_type": "date_range", "start_date": "2026-12-25", "end_date": "2026-12-25" },
    { "rule_type": "date_range", "start_date": "2026-12-28", "end_date": "2026-12-28" }
  ]
}
```

### 11. 세종어린이천문대 (세종)

- 동절기 운영시간: `14:30~23:00 (휴게 17:00~18:40), 일·월요일 휴무, 매달 29~31일 휴무`
- 입장 마감: (빈칸)
- 휴무: `일`, `월`
- 결과: 파싱됨 (상태가 '확인 필요'라 코스에는 안 쓰임).

```json
{
  "open_all_year": false,
  "place_hours": [
    { "season": "동절기", "open_time": "14:30", "close_time": "17:00" },
    { "season": "동절기", "open_time": "18:40", "close_time": "23:00" }
  ],
  "closure_rules": [
    { "rule_type": "weekday", "weekday": 7 },
    { "rule_type": "weekday", "weekday": 1 },
    { "rule_type": "month_days", "month_days": [29, 30, 31] }
  ]
}
```

### 12. 조치원문화정원 (세종)

- 동절기 운영시간: `09:00~22:00 (휴게 12:00~13:00, 18:00~19:00), 매주 월요일·공휴일 휴무 (기억공간 터는 월요일만 휴무)`
- 입장 마감: (빈칸)
- 휴무: `월`, `명절·신정`
- 결과: 부분 파싱. "기억공간 터는 공휴일에 엶"은 담을 칸이 없음 → parse_failures(partial, reason "구역 예외"). 휴무 칸의 '명절·신정'은 원문의 공휴일 휴무에 들어가므로 따로 넣지 않는다.

```json
{
  "open_all_year": false,
  "place_hours": [
    { "season": "동절기", "open_time": "09:00", "close_time": "12:00" },
    { "season": "동절기", "open_time": "13:00", "close_time": "18:00" },
    { "season": "동절기", "open_time": "19:00", "close_time": "22:00" }
  ],
  "closure_rules": [
    { "rule_type": "weekday", "weekday": 1 },
    { "rule_type": "holiday", "note": "기억공간 터는 월요일만 휴무" }
  ]
}
```

### 13. 돈스 (세종)

- 동절기 운영시간: `월~금 11:00~15:00(주문 마감 14:30), 토 11:00~16:00(주문 마감 15:30), 일요일 휴무, 재료 소진 시 조기 마감`
- 입장 마감: `평일 14:30 / 토 15:30 (주문 마감)`
- 휴무: `일`
- 결과: 파싱됨. 공휴일 영업 여부는 원문에 없어 규칙을 만들지 않는다.

```json
{
  "open_all_year": false,
  "place_hours": [
    { "season": "동절기", "weekdays": [1, 2, 3, 4, 5], "open_time": "11:00", "close_time": "15:00", "last_entry": "14:30" },
    { "season": "동절기", "weekdays": [6], "open_time": "11:00", "close_time": "16:00", "last_entry": "15:30", "note": "재료 소진 시 조기 마감" }
  ],
  "closure_rules": [
    { "rule_type": "weekday", "weekday": 7 }
  ]
}
```

### 14. 백제문화단지 (부여)

- 동절기 운영시간: `동절기(11~2월) 09:00~17:00 / 매주 월요일·1월 1일 휴관 (월요일이 공휴일이면 다음 날 휴관)`
- 입장 마감: `16:30 (매표 종료 30분 전까지)`
- 휴무: `월`, `명절·신정`
- 결과: 부분 파싱. 원문에는 설·추석이 없는데 휴무 칸에는 '명절·신정'이 있음 → 원문대로 1월 1일만 넣고 parse_failures(partial, reason "칸끼리 다름: 설·추석").

```json
{
  "open_all_year": false,
  "place_hours": [
    { "season": "동절기", "months": [11, 12, 1, 2], "open_time": "09:00", "close_time": "17:00", "last_entry": "16:30" }
  ],
  "closure_rules": [
    { "rule_type": "weekday", "weekday": 1, "shift_if_holiday": true },
    { "rule_type": "fixed_date", "month": 1, "month_days": [1] }
  ]
}
```

### 15. 백마강 유람선(구드래나루터) (부여)

- 동절기 운영시간: `동절기 09:00~17:00 (koreacharts, 기상·운항 상황에 따라 다름) / 팀 조사표·다른 정보는 09:00~16:00 → 출처끼리 다름`
- 입장 마감: (빈칸)
- 휴무: (빈칸)
- 결과: **parse_failures로 보냄.** reason "출처끼리 다름(닫는 시각 17:00 / 16:00)". 휴무는 모름.

```json
{ "open_all_year": null, "place_hours": [], "closure_rules": [] }
```

### 16. 부여 중앙시장 (부여)

- 동절기 운영시간: `점포별로 다름 / 장날 5·10·15·20·25·30일`
- 입장 마감: (빈칸)
- 휴무: (빈칸)
- 결과: **parse_failures로 보냄.** reason "점포별". 장날은 휴무가 아니므로 closure_rules를 만들지 않는다 (태그 재료로는 쓸 수 있음).

```json
{ "open_all_year": null, "place_hours": [], "closure_rules": [] }
```

### 17. 국립부여박물관 (부여)

- 동절기 운영시간: `09:00~18:00 (마감 30분 전까지 입장). 상설전시실 개편으로 2026.7.28~2027.1.25에는 백제대향로관·어린이박물관만 운영, 무료입장권이 있어야 입장`
- 입장 마감: `17:30`
- 휴무: `월`, `명절·신정`
- 결과: 부분 파싱. 원문에 휴관 문구가 없어 휴무 칸을 씀. 개편 기간은 문을 닫는 게 아니라 일부만 여는 것 → closure_rules에 넣지 않고 note + parse_failures(partial, reason "부분 운영 기간").

```json
{
  "open_all_year": false,
  "place_hours": [
    { "season": "동절기", "open_time": "09:00", "close_time": "18:00", "last_entry": "17:30" }
  ],
  "closure_rules": [
    { "rule_type": "weekday", "weekday": 1 },
    { "rule_type": "fixed_date", "month": 1, "month_days": [1] },
    { "rule_type": "named_holiday", "holiday_names": ["seollal", "chuseok"] }
  ]
}
```

### 18. 청남대 (청주)

- 동절기 운영시간: `12~1월 09:00~17:00, 매주 월요일(공휴일이면 다음 첫 평일)·1월 1일·설·추석 당일 휴관`
- 입장 마감: `15:30 (12~1월)`
- 휴무: `월`, `명절·신정`
- 결과: 파싱됨. months [12,1]이라 11월·2월 운영시간은 모름 (rules.json 기본 11~2월로 채우지 않는다).

```json
{
  "open_all_year": false,
  "place_hours": [
    { "season": "동절기", "months": [12, 1], "open_time": "09:00", "close_time": "17:00", "last_entry": "15:30" }
  ],
  "closure_rules": [
    { "rule_type": "weekday", "weekday": 1, "shift_if_holiday": true, "note": "공휴일이면 다음 첫 평일" },
    { "rule_type": "fixed_date", "month": 1, "month_days": [1] },
    { "rule_type": "named_holiday", "holiday_names": ["seollal", "chuseok"], "holiday_scope": "당일" }
  ]
}
```

### 19. 문의문화유산단지 (대청호) (청주)

- 동절기 운영시간: `11~2월 09:00~17:00 (입장 마감 16:00), 매주 월요일 휴무(월요일이 공휴일이면 다음 날). 1월 1일·설·추석 당일은 14:00부터 개방(TourAPI 127032 기준)`
- 입장 마감: `16:00`
- 휴무: `월`
- 결과: 부분 파싱. "1월 1일·설·추석 당일은 14:00부터 개방"은 휴무가 아니라 늦게 여는 것인데 담을 칸이 없음 → parse_failures(partial, reason "특정일 늦은 개방"). 이대로면 1/1 오전 일정이 잘못 통과할 수 있다 (출처·충돌 참고).

```json
{
  "open_all_year": false,
  "place_hours": [
    { "season": "동절기", "months": [11, 12, 1, 2], "open_time": "09:00", "close_time": "17:00", "last_entry": "16:00" }
  ],
  "closure_rules": [
    { "rule_type": "weekday", "weekday": 1, "shift_if_holiday": true }
  ]
}
```

### 20. 청주 실내빙상장 (청주)

- 동절기 운영시간: `평일 09:00~22:00, 주말 09:00~18:00, 매주 월요일·공휴일 휴무 (매시 45분부터 15분 정빙)`
- 입장 마감: (빈칸)
- 휴무: `월`, `명절·신정`
- 결과: 파싱됨. 휴무 칸의 '명절·신정'은 원문의 공휴일 휴무에 들어간다. 정빙은 note.

```json
{
  "open_all_year": false,
  "place_hours": [
    { "season": "동절기", "weekdays": [1, 2, 3, 4, 5], "open_time": "09:00", "close_time": "22:00", "note": "매시 45분부터 15분 정빙" },
    { "season": "동절기", "weekdays": [6, 7], "open_time": "09:00", "close_time": "18:00", "note": "매시 45분부터 15분 정빙" }
  ],
  "closure_rules": [
    { "rule_type": "weekday", "weekday": 1 },
    { "rule_type": "holiday" }
  ]
}
```

## 출처·충돌

출처:
- 노션 📍 장소 풀 (collection 438abc8d-4ffb-8144-a2f8-000b571c7244), 지역 = 대전·공주·세종·부여·청주 전체 행을 12/20 오후 SQL로 조회. 칸: 장소명, 지역, 상태, 동절기 운영시간, 입장 마감, 휴무, 마지막 확인일.
- 규칙: 이태희 순서표 B3 (12/20), 월요일 시작 전 준비 2장 7번, 세팅 점검표 3-3.

충돌·못 정한 것:
- 노션 '휴무' 칸의 '명절·신정'은 "1/1 + 설·추석"인지, 당일인지 연휴인지 칸만으로는 알 수 없다. 이 문서는 1/1 + 설·추석(scope 모름)으로 읽었다. holidays seed(12/25, 1/1)에 설·추석이 없어 v0 12~1월 범위에서는 결과가 바뀌지 않는다.
- 문의문화유산단지처럼 "명절 당일 늦게 엶"을 담을 칸이 schema_draft.md에 없다. 기본안은 parse_failures로 남기고 사람이 정하는 것. 다른 안: 그날을 휴무로 넣기(보수적), 또는 place_hours에 날짜 지정 칸 추가 (B1 리뷰에서 결정).
- 휴무 칸과 원문이 다른 장소가 여럿 있다 (백제문화단지 설·추석, 국립세종도서관 '월' 없음, 공주한옥마을 체험관 기준). "원문 우선"은 이 문서의 제안이다.
- '확인 필요' 상태 장소(11·12·13번)도 파서 테스트용으로 넣었다. 상태가 '확인필요'라 코스에는 쓰이지 않는다.
- 계절 표시가 없을 때 season을 '동절기'로 두는 규칙은 노션 칸 이름에서 나온 제안이다. 국립공주박물관처럼 "계절 구분 없음"이 적힌 경우 '상시'로 바꾸는 규칙은 넣지 않았다 (예시 20개에 포함 안 함).
- 장소 풀 운영시간 값은 대부분 12/16~12/18 확인값이다 (마지막 확인일 기준). 데모 코스 장소는 B11에서 7일 이내 재확인이 필요하다.
