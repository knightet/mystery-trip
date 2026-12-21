---
name: pr-review
description: 내 PR을 올리기 전에 점검하거나 팀원의 PR을 리뷰할 때 쓴다. 담당 구역, 비밀값, 숨김 규칙, 최신 기획 반영, 시간대·규칙 숫자, 테스트를 확인한다.
---

# PR 점검·리뷰

## 순서
1. PR 설명의 프롬프트 번호(B0–B12 · A1–A9 · C0–C10)와 담당을 확인하고, 바뀐 파일이 그 담당 폴더 안인지 본다.
2. `/code-review`로 버그를 먼저 보고, 아래 체크리스트를 하나씩 확인한다. 배포 전이면 `/security-review`도.
3. 결과를 "꼭 고칠 것 / 고치면 좋은 것 / 질문" 세 묶음으로 한국어로 적는다. 파일·줄 번호와 이유를 같이 적는다.

## 체크리스트
- [ ] .env, local.properties, *.jks, 키 값, 토큰이 diff에 없다
- [ ] 앱 코드에 서버 키(카카오 REST·LLM·Supabase·TMAP·ODsay·공공데이터)가 없다. 앱 키는 카카오 네이티브 앱 키만
- [ ] 담당 폴더 밖 수정이 없다 (있으면 이유가 PR에 있다)
- [ ] 잠긴 단계 응답에 장소 이름·하차 정류장 키가 없다. 좌표·경로는 docs/decisions.md 12/20 결정대로다
- [ ] 숨김 처리가 serialize_public_step / serialize_card 한 곳에만 있다
- [ ] LLM이 장소 풀 밖 place_id를 쓸 수 없다
- [ ] 시간·예산·막차 계산은 validator에만 있다
- [ ] 규칙 숫자를 코드에 직접 쓰지 않고 config/rules.json에서 읽는다
- [ ] 날짜·시각은 now_kst()(Asia/Seoul)로 얻는다. datetime.now()를 바로 쓰지 않는다
- [ ] AI↔서버 모양은 packages/contracts/agent_io를 쓴다
- [ ] 카카오 응답을 저장하지 않는다 (kakao_place_id, kakao_place_url만)
- [ ] 사용자 위치를 서버에 저장하지 않는다
- [ ] 사진을 서버(디스크·DB·로그·Storage)에 남기지 않는다
- [ ] 미션 건너뛰기가 어디서도 막히지 않는다
- [ ] 없앤 것(테마 선택, 힌트 문장·맞히기, 데이트 카테고리)을 다시 넣지 않았다
- [ ] 화면 문구가 res/values/strings.xml, res/values-en/strings.xml에 있다 (하드코딩 아님)
- [ ] 생성물을 손으로 고치지 않았다
- [ ] [contract]/[db] 변경이면 contract-change 절차를 따랐다 ([contract] 3명, [db] 이태희 + 1명)
- [ ] pytest가 네트워크·실제 DB 없이 돈다
- [ ] 테스트·린트 명령과 결과가 PR에 적혀 있다 (서버: ruff check . && pytest / 앱: ./gradlew assembleDebug test)

## 하지 않는 것
- 리뷰하면서 남의 브랜치에 직접 커밋하지 않는다.
- 승인과 머지는 사람이 한다.
