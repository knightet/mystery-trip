# scripts/ingest — 장소 풀 넣기 (B3·B4)

저장소 루트에서 실행한다. 결과 파일은 `scripts/ingest/out/`에 생긴다 (커밋하지 않음).

| 순서 | 명령 | 하는 일 |
| --- | --- | --- |
| 1 | `.venv\Scripts\python -m scripts.ingest.notion_import --dry-run` | 노션 내보내기(data/raw/notion_*_v0.json)를 나눠 보기만 함. parse_failures.csv, categories_cut.csv, import_preview.json |
| 2 | `.venv\Scripts\python -m scripts.ingest.coverage_report` | 지역별 검증완료·맛집·빈칸 표 (out/coverage.md) |
| 3 | `.venv\Scripts\python -m scripts.ingest.notion_import` | DB에 넣기 (.env의 DATABASE_URL). 다시 돌려도 중복 없음 |
| 4 | `.venv\Scripts\python -m scripts.ingest.tourapi_coords --manual-only --apply` | data/raw/coords_manual.csv 좌표 넣기 → 노션 '검증 완료'인 곳은 검증완료로 올림 |
| 4' | `.venv\Scripts\python -m scripts.ingest.tourapi_coords --apply` | TourAPI 승인 뒤 (TOUR_API_KEY, TOUR_API_SEARCH_URL) |
| 4'' | `.venv\Scripts\python -m scripts.ingest.tourapi_overview --apply` | TourAPI detailCommon2 개요 → places.story (story가 빈 곳만). 받은 글은 data/raw/tour_overview.json에 모아 두고 db_setup이 다시 씀 |
| 5 | `.venv\Scripts\python -m scripts.ingest.kakao_ids --apply` | kakao_place_id·place_url만 저장 (KAKAO_REST_API_KEY) |
| 6 | `.venv\Scripts\python -m scripts.ingest.coverage_report --db` | DB 기준 점검 |

- 운영시간·휴무 파서 규칙과 기대 결과: docs/sample_strings.md (pytest가 그 문서를 그대로 읽어 확인).
- coords_review.csv에 남은 장소: TourAPI 후보 중 같은 곳이 있으면 data/raw/coords_tourapi_pick.csv(name,region,contentid,title,lat,lng — lat·lng는 그 응답의 mapy·mapx)에 적는다. TourAPI에 없으면 공식 출처로 coords_manual.csv에 적는다.
- kakao_review.csv에 남은 장소는 사람이 골라 `data/raw/kakao_pick.csv`(name,region,kakao_place_id)에 적는다. 다음 실행부터 검색보다 먼저 쓴다. 이름에 쉼표가 있으면 따옴표로 감싼다.

## 예시 코스 (B7 대체 코스)

- `db/seed/example_courses.json`에 장소 이름으로 적고 `.venv\Scripts\python -m scripts.ingest.example_courses --apply`로 넣는다.
- 넣을 때 코스마다 `check` 조건(날짜·출발·귀가·예산)으로 B5 검증 엔진을 돌려 통과하면 `fallback_ready=true`, 결과는 `last_validation`. 이동 시간은 B6 `app.transit`이 필요하다.

## 데모 코스 (B11)

- 데모 코스는 `db/seed/example_courses.json`에서 `"demo"` 키가 있는 `DEMO-D1`·`DEMO-D2`다 (안건 9 기본안 대전).
- `.venv\Scripts\python -m scripts.ingest.demo_check [--on 날짜] [--demo-date 날짜] [--all-stops]`: 확인일 7일 이내, 12/25·12/31·1/1·월요일·데모 날짜에 여는지, 검증 통과, 하차 정류장·미션 글 메모 표 (DB 읽기만, out/demo_check.md).
- `.venv\Scripts\python -m scripts.ingest.demo_seed --write`: 데모 장소 값을 `db/seed/demo.sql`로 다시 만든다 (DB 읽기만). demo.sql은 Supabase SQL editor에서 돌리면 데모 장소가 사본대로 돌아온다.
