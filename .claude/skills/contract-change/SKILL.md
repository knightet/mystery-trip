---
name: contract-change
description: API 계약(packages/contracts/openapi.yaml, config/*.json, agent_io/, examples/)이나 DB 스키마(db/migrations)를 바꿔야 할 때 쓴다. 필드 추가·삭제, 공개 방식·카테고리·지역·일정 강도·규칙 숫자(rules.json) 변경, AI↔서버 모양 변경, 테이블 컬럼 추가가 해당한다.
---

# 계약·DB 변경 절차

연결 프롬프트: B1(DB 테이블), B2(API 계약 v0). 계약의 기준은 B2에서 머지된 packages/contracts다.

## 계약에 들어 있는 것
- openapi.yaml (/api/v1)
- config/: regions.json, categories.json, intensity.json, reveal_modes.json, rules.json (규칙 숫자와 출처)
- agent_io/: Candidate, PlanDraft, ValidationResult, 도구 3개(list_candidates, get_travel, validate_plan) 입출력. 서버와 AI 파이프라인이 모두 이것만 쓴다
- examples/*.json: 앱 가짜 API가 그대로 읽는다

## 절차
1. 바꾸기 전에 팀 채팅에 "[contract] 무엇을, 왜" 또는 "[db] 무엇을, 왜"를 올리고 합의한다.
2. 계약 변경은 이태희가 PR을 올린다. 제목 앞에 [contract], 3명 모두 승인 후 머지한다.
3. DB는 db/migrations의 새 번호 파일로만 바꾼다. 머지된 파일은 고치지 않는다. [db] 태그, 이태희 + 1명 승인.
   if not exists로 두 번 적용해도 깨지지 않게 한다.
4. examples/*.json도 같이 고쳐 앱 가짜 API가 깨지지 않게 한다. examples는 스키마 검증을 통과해야 한다.
5. 머지 후 각자 자기 쪽 모델을 다시 맞춘다.
   - 서버·AI: agent_io를 import해서 쓴다.
   - 앱: kotlinx.serialization 손 작성(C1). 생성으로 바꿀지는 결정 대기 — docs/decisions.md.
   - 생성 스크립트를 쓰기로 했다면 다시 실행하고, 생성물은 손으로 고치지 않는다.
6. 에이전트는 계약 파일을 직접 고치지 않고 변경안만 작업 보고 끝에 적는다 (이태희 작업일 때만 직접 수정).
7. 머지되면 팀 채팅에 알린다.

## 12/20 회의 결과에 따라 바뀔 수 있는 곳 (결정 대기 — docs/decisions.md를 따른다)
- 잠긴 단계 좌표·경로 → TripStepPublic에 경로선 또는 좌표 칸 (reveal-rules)
- 사진 AI 판정 → mission 요청에 사진(선택, multipart) + B9-1 프롬프트
- 쇼핑·거리 → categories.json 6개 / 7개
- 점검표 2-3 제안: CourseCard에 booking_recommended, risk_flags, transit_is_estimate
