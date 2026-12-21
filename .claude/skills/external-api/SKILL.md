---
name: external-api
description: 외부 API(카카오 로컬·대중교통·지도, ODsay, TMAP, TAGO, TourAPI, 기상청, LLM)를 연동하거나 키·호출 한도·캐시를 다룰 때 쓴다. apps/api/app/transit/ 와 scripts/ingest/ 의 API 호출 작업이 해당한다.
---

# 외부 API 연동 (B 이태희, LLM은 A 임소영)

연결 프롬프트: B4(TourAPI 좌표·카카오 id), B6(이동 시간·막차), LLM은 A1

## 공통
- 키는 서버 .env에만 둔다. 새 키는 .env.example에 이름만 추가한다. 키 값을 코드·로그·PR·노션·이슈에 붙이지 않는다.
- 앱에 들어가는 키는 카카오 네이티브 앱 키뿐이다 (apps/android/local.properties). 카카오 REST 키는 서버에서만.
- API마다 어댑터 하나 뒤에 두고 실제 호출은 그 파일에서만 한다.
- 테스트는 녹화한 응답(fixtures)으로 돌린다. pytest는 네트워크 없이. 실제 키 테스트는 @pytest.mark.live로 표시하고 CI에서 뺀다.
- 실패하면 예외 대신 추정값 + confidence='estimate'를 돌려준다.
- 요청 사이 간격과 재시도(점점 길게 기다리기)를 둔다. 하루 한도의 80%를 넘으면 경고 로그를 남긴다.
- 엔드포인트 이름·파라미터를 지어내지 않는다. 공식 문서와 승인 화면 주소, 붙여 넣은 예시 응답을 따른다.

## 이동 시간 (기획서 4-2, 5-2)
- 기본은 좌표 거리 추정: 직선거리 × 1.3. 1.2km까지 도보(분속 70m), 넘으면 시내버스 추정(평균 속도 + 대기 10분). 숫자는 rules.json.
- TMAP은 config/demo_legs.json에 있는 데모 구간만 부른다. 결과는 travel_cache에 24시간 미만만 보관.
- ODsay는 보조.
- 시외 이동·막차는 transit_routes(seed)에서만 읽고 API로 부르지 않는다.
- 카카오 대중교통은 화면 표시용 실시간 조회만 한다. 저장하지 않는다 (기획서 12/18 5-2, 합의됨).
  누가 부르는지(앱 / 서버가 대신)는 잠긴 단계 경로 결정(12/20 결정 대기, reveal-rules)을 따른다.

## 하루 무료 한도 (기획서 5-2, 12/20 기준)
- 카카오 로컬 키워드 검색·주소 변환: 각 100,000
- 카카오 대중교통 경로: 1,000. 사용자 수만큼 늘어나니 데모 규모로 계산한다
- 카카오 지도 SDK: 300,000
- TMAP 대중교통: 하루 10건 무료, 넘으면 건당 0.88원. 유료 사용은 회의에서 정한 뒤 등록. 코드의 하루 호출 상한 기본값 10, 넘으면 부르지 않고 추정값
- ODsay: 하루 30건 (공식 Basic). 넘으면 건당 25원. 서버 키는 IP 등록 (배포 뒤)
- TAGO 10,000 / TourAPI 약 1,000 (확인 필요) / 기상청 단기예보 10,000

## 저장 규칙 (AGENTS.md 데이터 규칙과 같음)
- 카카오 응답(좌표·이름·길찾기 결과)은 저장하지 않는다. 저장해도 되는 것은 kakao_place_id, kakao_place_url뿐이다.
- 카카오 로컬 '키워드로 장소 검색'은 kakao_place_id, place_url 찾기에만 쓰고 좌표·이름은 버린다.
- travel_cache에는 TMAP(24시간 미만)과 팀 측정값만 넣는다.
- 시외버스·기차 시간표는 팀이 넣은 seed 값을 쓰고 매번 API로 부르지 않는다.

## TourAPI·공공데이터
- 한국관광공사 국문 관광정보 서비스의 '키워드 검색 조회'로 mapx(경도)·mapy(위도)만 가져온다. source_url, checked_at을 남긴다.
- 서비스 주소 버전(KorService1/2)과 파라미터는 공공데이터포털 승인 화면 주소를 따른다.
- 여러 개가 걸리면 넣지 않고 coords_review.csv로 남긴다.
- 승인 전이면 data/raw/coords_manual.csv(이름, 지역, lat, lng, 출처)를 읽는다.
- 키 이름: B0는 TOUR_API_KEY. 점검표(12/20)는 TourAPI·TAGO·특일이 한 인증키면 DATA_GO_KR_SERVICE_KEY 하나로 쓰자고 제안. 승인 화면에서 확인 후 docs/decisions.md에 적은 이름을 쓴다.
- 공휴일은 v0에서 seed로 직접 넣는다. 특일 API는 v1.

## LLM
- 모델은 12/20 결정 대기 — docs/decisions.md. 이름은 LLM_MODEL, 키는 LLM_API_KEY.
- 코스 조합과 태그·미션 문장에 서로 다른 모델을 쓸 수 있게 LLM_MODEL_PLANNER, LLM_MODEL_TEXT로 나눠 둘 수 있다 (제안).
- 타임아웃 60초, 토큰 상한을 둔다.

## 12/21 첫날 확인할 것
- 카카오 대중교통 길찾기가 대전 → 공주 같은 시외 구간을 주는가
- 카카오 대중교통 경로를 서버가 대신 부를 때 약관상 문제없는가
- ODsay·TMAP·TourAPI 실제 하루 한도
