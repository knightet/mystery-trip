<!-- 제목 예) feat(agent): 검증 실패 이유로 재조합 루프 추가 · 계약 변경이면 [contract], DB 변경이면 [db]를 앞에 붙인다 -->

## 무엇을 바꾸나
-

## 프롬프트 번호·담당
- 프롬프트: B__ / A__ / C__
- 담당: A 임소영 / B 이태희 / C 민태홍

## 테스트·린트 결과
<!-- 실행한 명령과 통과 여부를 적는다 -->
- 서버: `ruff check . && pytest` →
- 앱: `./gradlew assembleDebug test` →

## 확인한 것 (pr-review 스킬 체크리스트 요약)
- [ ] 내 담당 폴더만 바꿨다 (아니면 이유: )
- [ ] .env, local.properties, *.jks, 키 값, 토큰이 diff에 없다
- [ ] 앱 코드에 서버 키(카카오 REST·LLM·Supabase·TMAP·ODsay·공공데이터)가 없다
- [ ] 숨김 규칙을 깨지 않는다 (도착 전 장소 이름·하차 정류장 키 없음, 숨김은 serialize_card / serialize_public_step에서만)
- [ ] 규칙 숫자는 config/rules.json에서 읽는다. 시간·예산·막차 계산은 validator에만 있다
- [ ] 카카오 응답을 저장하지 않는다 (kakao_place_id, kakao_place_url만)
- [ ] 사용자 위치·미션 사진을 서버에 남기지 않는다
- [ ] 화면 문구는 strings.xml(한·영)에 있다 (앱 변경일 때)
- [ ] [contract]/[db] 변경이면 contract-change 절차를 따랐다 ([contract] 3명, [db] 이태희 + 1명 승인)
- [ ] 새 환경 변수는 .env.example에 이름만 추가하고 아래에 적었다

## 기본안으로 진행한 안건
<!-- docs/decisions.md의 "결정" 칸이 비어 기본안대로 했다면: "기본안으로 진행(안건 n)" -->
- 없음

## 다른 담당자에게 요청할 변경
- 없음

## 화면·로그 (있으면)
<!-- 화면이 바뀐 PR은 스크린샷 -->
