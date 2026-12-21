# apps/android — 담당 C 민태홍

(12/16 초안의 apps/web/AGENTS.md를 대신한다. 루트 AGENTS.md를 먼저 읽는다.)

## 스택
- Kotlin + Jetpack Compose, 카카오맵 Android SDK v2.
- 패키지명은 민태홍이 정한다. 정해지면 docs/decisions.md에 적는다.

## 키와 설정
- 키·주소는 local.properties에만 둔다 → Gradle에서 BuildConfig로 읽는다.
  - KAKAO_NATIVE_APP_KEY, API_BASE_URL, USE_FAKE_API, 서명 키 경로·비밀번호
- 앱에 넣는 키는 카카오 네이티브 앱 키 하나뿐이다. 카카오 REST·LLM·Supabase·TMAP·ODsay·공공데이터 키는 앱에 넣지 않는다.
- local.properties, *.jks는 커밋하지 않는다.
- 카카오 개발자 콘솔에 키 해시를 디버그·릴리스 둘 다 등록한다 (릴리스 키 해시는 서명 APK를 만들 때).

## 서버와 모델
- API 모양은 packages/contracts/openapi.yaml을 따른다.
- 앱 모델은 kotlinx.serialization으로 손으로 맞춘다 (C1). 생성으로 바꿀지는 결정 대기 — docs/decisions.md를 따른다.
- 가짜 API(USE_FAKE_API)는 packages/contracts/examples/*.json을 그대로 읽는다. 손으로 만든 JSON 금지.
- 계약이 바뀌면 examples도 같이 바뀐다. 앱에서 계약을 직접 고치지 않고 contract-change 절차로 요청한다.
- 시각은 KST(Asia/Seoul)로 보여 준다.

## 화면 규칙
- 문구는 res/values/strings.xml(한국어)과 res/values-en/strings.xml(영어)에만 쓴다. 코드에 하드코딩 금지.
- 잠긴 단계 정보는 서버가 주지 않는다. 앱에서 추측·하드코딩해 보여 주지 않는다.
- 잠긴 단계의 좌표·경로를 어떻게 받아 그릴지는 docs/decisions.md의 12/20 결정을 따른다.
- 경로 결과에 목적지 이름이 들어 있으면 화면에서 뺀다.
- 지도 위 카카오 로고를 가리지 않는다.
- 카카오 응답(좌표·이름·길찾기 결과)을 SharedPreferences·DB·파일에 저장하지 않는다. 화면 표시용 실시간 조회만.
- 사용자 위치는 도착 판정에만 쓰고 저장하지 않는다. 위치를 못 쓰면 "도착했어요" 버튼으로 공개한다.
- 미션은 모두 건너뛸 수 있어야 한다.
- 사진 미션: 12/20 결정 대기 — docs/decisions.md를 따른다.
  - (가) v0에 사진 AI 판정: 사진을 서버 판정에 보내고, 통과하면 도장 (C3). 서버는 판정 후 사진을 바로 버린다.
  - (나) v1로 미룸: 사진을 찍으면 완료(서버로 보내지 않음).

## 완료 전
- `./gradlew assembleDebug test` 통과
- 바꾼 화면은 스크린샷을 PR에 붙인다.
- 보고 형식은 루트 AGENTS.md를 따른다.
