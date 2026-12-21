# CLAUDE.md

@AGENTS.md

이 저장소의 규칙은 AGENTS.md에 있다 (위 줄로 불러온다).
작업 폴더에 AGENTS.md가 따로 있으면 (예: apps/android/AGENTS.md) 그것도 읽는다.

## 시작할 때
1. AGENTS.md, docs/spec.md, docs/decisions.md를 먼저 읽는다. 노션은 볼 수 없다.
2. 작업에 맞는 스킬(.claude/skills/<이름>/SKILL.md)을 읽는다. 기획이 헷갈리면 trip-spec.
3. 작업 요청자(A 임소영 / B 이태희 / C 민태홍)와 담당 폴더를 확인한다. 모르면 묻는다.
4. 큰 작업은 계획을 먼저 보여 주고 시작한다 (Plan 모드).

## 공통 규칙 (자세한 건 AGENTS.md)
- 담당 폴더만 고친다. 밖을 고쳐야 하면 멈추고 "다른 담당자에게 요청할 변경"으로 적는다.
- docs에 없는 사실은 지어내지 말고 묻는다. 문서·스킬과 프롬프트가 다르면 멈추고 묻는다.
- AI ↔ 서버 모양은 packages/contracts/agent_io만 쓴다. 계약·DB 변경은 contract-change 절차.
- DB는 psycopg 3 + DATABASE_URL로만 접근한다. 마이그레이션은 db/migrations의 SQL 파일이다.
- 날짜·시각은 Asia/Seoul. 현재 시각은 app/clock.py의 now_kst() (DEMO_DATE 우선).
- 규칙 숫자는 packages/contracts/config/rules.json에서만 읽는다.
- pytest는 네트워크·실제 DB 없이 돈다 (fixtures, 가짜 저장소). 명령은 저장소 루트에서 `.venv\Scripts\python -m pytest apps/api -q`.
- 키 값은 어디에도 쓰지 않는다. 앱에는 카카오 네이티브 앱 키만, 나머지는 서버 .env만.
- 커밋·푸시·PR 생성은 사용자가 요청할 때만 한다.

## 멈출 때
- 같은 오류를 3번 고쳐도 안 되면 멈추고, 시도한 것과 원인 추정을 적는다.
- docs/decisions.md의 "결정" 칸이 비어 있으면 "기본안" 칸대로 진행하고 보고에 적는다. 기본안도 없을 때만 멈추고 묻는다.

## 끝날 때 보고 (한국어)
1. 바꾼 파일
2. 실행 방법
3. 테스트 결과 (명령과 통과 여부)
4. 남은 문제·가정
5. 다른 담당자에게 요청할 변경 (없으면 "없음")
