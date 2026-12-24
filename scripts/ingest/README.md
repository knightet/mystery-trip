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
| 7 | `.venv\Scripts\python -m scripts.ingest.transit_timetable --apply` | 교통편 실제 시각표(db/seed/transit_timetable.json, 출처·확인 날짜 포함) → transit_routes.departures. notion_import가 교통편을 다시 만들므로 그 뒤에 돌린다 (db_setup은 자동) |
| 7-1 | `.venv\Scripts\python -m scripts.ingest.direct_routes --apply` | 바로 가는 차(db/seed/direct_routes.json, 출처·확인 날짜 포함) → direct_routes. 표를 통째로 바꾼다 (db_setup은 자동) |

- 운영시간·휴무 파서 규칙과 기대 결과: docs/sample_strings.md (pytest가 그 문서를 그대로 읽어 확인).
- coords_review.csv에 남은 장소: TourAPI 후보 중 같은 곳이 있으면 data/raw/coords_tourapi_pick.csv(name,region,contentid,title,lat,lng — lat·lng는 그 응답의 mapy·mapx)에 적는다. TourAPI에 없으면 공식 출처로 coords_manual.csv에 적는다.
- kakao_review.csv에 남은 장소는 사람이 골라 `data/raw/kakao_pick.csv`(name,region,kakao_place_id)에 적는다. 다음 실행부터 검색보다 먼저 쓴다. 이름에 쉼표가 있으면 따옴표로 감싼다.

## 영어 이름

- 장소를 더하거나 이름을 바꾸면 `data/place_names_en.csv`(region,name,name_en)에도 한 줄 적는다. 이름은 DB의 `places.name`과 똑같이 쓴다.
- 영어 이름은 로마자 + 뜻으로 적는다 (마곡사 → Magoksa Temple). 표에 없으면 영어 여행에서도 한국어 이름만 나온다.

## 장소 사진

- 도착한 장소의 이름 뒤에 깔 사진 주소는 `data/place_photos.csv`(region,name,photo_url,source_url,checked_at)에 적는다. 이름은 DB의 `places.name`과 똑같이 쓴다. 표에 없으면 앱은 사진 없이 보라색 배경을 보여 준다.
- TourAPI `searchKeyword2`의 `firstimage`나 `detailImage2`의 `originimgurl` 가운데 **`cpyrhtDivCd`가 `Type1`(공공누리 제1유형, 출처 표시)인 것만** 쓴다. `Type3`은 고칠 수 없는 조건이라, 자르고 어둡게 덮는 이 화면에는 쓰지 않는다.
- 사진 파일은 저장하지 않고 주소만 적는다 (`http://`는 `https://`로 바꿔 적는다). `source_url`에는 키를 넣지 않는다.
- 꼭 눈으로 보고 넣는다. 관광공사 자료에 다른 곳 사진이 붙어 있기도 하다 (정읍 이오일스페이스에 고흥우주발사전망대 사진). 12/23에 209곳을 골랐다.

## 퀴즈에서 같은 답으로 볼 말

- 말끝(김구입니다), 숫자·단위(5.6 = 5.6km), 긴 낱말의 작은 오타는 서버가 알아서 맞다고 본다 (`apps/api/app/services/answers.py`).
- 다른 이름이 있으면 `data/quiz_aliases.csv`(region,name,answer,also)에 한 줄 적는다. answer는 DB의 정답과 똑같이, also는 `|`로 나눈다. `*`는 아무 글자나 (학교*많*).

## 노션 밖 보강 장소·교통편

- `data/notion_extra.json`(커밋함)에 노션 내보내기와 같은 모양으로 적고 `.venv\Scripts\python -m scripts.ingest.notion_extra --apply`로 넣는다 (미리보기는 `--apply` 없이). db_setup은 노션 가져오기 뒤에 자동으로 넣는다.
- 공식 출처 값만 적는다. 장소 좌표는 TourAPI mapy·mapx와 contentid, 카테고리는 같은 파일의 `themes`.
- 12/22: 세종 맛집 진주냉면 남가옥(TourAPI 2905710), 세종 오는 편 BRT B2(세종도시교통공사). 세종이 지역 기준(맛집 3곳)을 넘고 돌아오는 차가 생겼다.

## 예시 코스 (B7 대체 코스)

- `db/seed/example_courses.json`에 장소 이름으로 적고 `.venv\Scripts\python -m scripts.ingest.example_courses --apply`로 넣는다.
- 넣을 때 코스마다 `check` 조건(날짜·출발·귀가·예산)으로 B5 검증 엔진을 돌려 통과하면 `fallback_ready=true`, 결과는 `last_validation`. 이동 시간은 B6 `app.transit`이 필요하다.

## 보강 미션 (노션 밖)

- `data/place_missions_extra.csv`(커밋함)에 적고 `.venv\Scripts\python -m scripts.ingest.missions_extra --apply`로 넣는다 (미리보기는 `--apply` 없이).
- 노션 퀴즈를 공식 출처로 확인했으면 `replaces`에 기존 글 앞부분을 적어 그 행을 바꾼다. 정답이 장소 이름 안에 있는 퀴즈는 올리지 말고 찾기·기록 미션을 더한다.
- notion_import는 장소 미션을 지우고 다시 넣으므로, 끝에 이 파일을 자동으로 다시 넣는다.

## 데모 코스 (B11)

- 데모 코스는 `db/seed/example_courses.json`에서 `"demo"` 키가 있는 `DEMO-D1`·`DEMO-D2`다 (둘 다 부여, 12/24 이태희 결정).
- `.venv\Scripts\python -m scripts.ingest.demo_check [--on 날짜] [--demo-date 날짜] [--all-stops]`: 확인일 7일 이내, 12/25·12/31·1/1·월요일·데모 날짜에 여는지, 검증 통과, 하차 정류장·미션 글 메모 표 (DB 읽기만, out/demo_check.md).
- `.venv\Scripts\python -m scripts.ingest.demo_seed --write`: 데모 장소 값을 `db/seed/demo.sql`로 다시 만든다 (DB 읽기만). demo.sql은 Supabase SQL editor에서 돌리면 데모 장소가 사본대로 돌아온다.

## v1 지역 넣기 (논산·금산·옥천)

regions.json([contract])에 들어가기 전에도 DB에 미리 넣을 수 있다. 앱에는 regions.json 머지 + rules.json 기준(검증완료 수·맛집 수)을 넘을 때 켜진다.

1. `db/migrations/0002_v1_regions.sql` 적용 (`[db]` PR, 이태희 + 1명 승인. `scripts.db_setup`이 번호순으로 돈다).
2. 노션 v1 내보내기(`data/raw/notion_places_v1.json`·`notion_themes_v1.json`·`notion_transit_v1.json`, 커밋 금지)를 넣는다.
   `.venv\Scripts\python -m scripts.ingest.notion_import --extra-regions 논산,금산,옥천 --places data/raw/notion_places_v1.json --themes data/raw/notion_themes_v1.json --transit data/raw/notion_transit_v1.json`
3. 공식 재확인: `data/raw/tourapi_recheck_v1.csv`(name,region,contentid,promote,hours_match,reason)를 적고
   `.venv\Scripts\python -m scripts.ingest.tourapi_recheck` (미리보기) → `--apply`. 좌표·출처를 TourAPI 공식 값으로 바꾸고, promote=1 맛집·카페를 검증완료로 올린다.
4. 이야기 칸: `.venv\Scripts\python -m scripts.ingest.tourapi_overview --apply` (story가 빈 곳만).
5. 예시 코스: `.venv\Scripts\python -m scripts.ingest.example_courses --seed db/seed/example_courses_v1.json --apply`.
6. 점검: `.venv\Scripts\python -m scripts.db_setup --check` (coverage_by_region).
