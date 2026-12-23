# db

Supabase(PostgreSQL 15+) 스키마와 seed. 근거는 `docs/schema_draft.md`.

## 적용

한 번에: 저장소 루트 `.env`에 `DATABASE_URL`(Supabase Session pooler)을 넣고

```powershell
.venv\Scripts\python -m scripts.db_setup
```

마이그레이션 → seed → 노션 가져오기 → 직접 입력 좌표 → 점검을 차례로 한다. 몇 번 돌려도 결과가 같다.
코드에서 쓰는 법은 `docs/db_usage.md`.

손으로 할 때:

1. Supabase → SQL Editor에 `migrations/0001_init.sql`을 붙여 넣고 Run. 두 번 Run해도 오류가 없어야 한다.
2. `seed/holidays.sql` Run → holidays 2행.
3. 장소·교통·예시 코스는 `scripts/ingest/notion_import.py`로 넣는다 (B3).

- 머지된 마이그레이션은 고치지 않는다. 바꿀 것은 `0002_...sql` 새 파일로 (`[db]` PR, 이태희 + 1명 승인).
- 모든 테이블에 RLS를 켜고 정책은 두지 않는다. 앱·anon 키로는 아무것도 못 읽는 게 정상이다. 정책을 추가해서 "고치지" 않는다.
- 카카오 좌표·이름·길찾기 칸, 사용자 위치·사진 칸은 만들지 않는다.

## 테이블

| 테이블 | 한 줄 설명 |
| --- | --- |
| places | 장소 풀. v0 5개 지역. `status='검증완료'`면 lat·lng 필수(제약). `notion_status`는 노션 원래 상태 |
| place_hours | 운영시간. 한 행 = 문 여는 구간 하나 (브레이크 타임은 행을 나눔) |
| closure_rules | 휴무 규칙 8종 (요일, n째 주, 매월 며칠, 해마다 같은 날, 공휴일, 공휴일 다음 날, 명절, 기간) |
| holidays | 공휴일. seed로 직접 입력 |
| place_missions | 미션 재료. 정답이 확인 안 된 퀴즈는 `answer_verified=false` |
| transit_routes | 대전 ↔ 지역 교통 (가는 편·오는 편 각각 한 행). 자정 넘는 막차는 `last_departure_next_day` |
| direct_routes | 대전을 거치지 않고 바로 가는 차와 서울 ↔ 지역·대전 (한 방향에 한 행). 값은 `db/seed/direct_routes.json` |
| example_courses | 예시 코스 (few-shot, 3회 실패 때 대체 코스, 홀드아웃) |
| generations | 코스 생성 기록 (조건, 후보, 안, 검증 결과, 시도 횟수) |
| trips | 여행 1회 (share_code로만 접근) |
| trip_steps | 여행 단계. 위치·사진 칸 없음 |
| travel_cache | 이동 시간 캐시. TMAP(24시간 미만)과 팀 측정값만. 카카오 금지 |
| eval_runs | 홀드아웃 측정 결과 |
| coverage_by_region (뷰) | 지역별 검증완료·맛집·좌표 대기 수 |

## 제안 칸 (schema_draft에 없던 것, B1 리뷰에서 확인)

`places.sub_tags, companions, activity_level, time_slots, weather_sensitive, reservation, notion_url` — 🏷 재분류 DB 값을 담는 칸 (docs/db_build_plan.md 4장). 모두 null 허용이라 비어 있어도 된다.
