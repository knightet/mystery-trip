---
name: course-planner
description: 코스 후보 3개를 만드는 생성 엔진(LLM)과 재조합 루프를 만들거나 고칠 때 쓴다. apps/api/app/agent/ 의 pipeline, 코스 조합 프롬프트, few-shot 예시, 재조합 횟수, 대체 코스 작업이 해당한다.
---

# 코스 생성 엔진 (A 임소영)

연결 프롬프트: A1·A2 (임소영 순서표), 서버 연결은 B7

생성(LLM)과 검증(규칙 코드)을 나눈 이중 구조다. 여기서 시간·예산 계산 코드를 새로 만들지 않고 validator를 도구로 부른다.

## 주고받는 모양
- 입력·출력은 packages/contracts/agent_io만 쓴다: Candidate, PlanDraft, ValidationResult,
  도구 3개(list_candidates, get_travel, validate_plan)의 입출력.
- 서버(B7)는 apps/api/app/agent/pipeline.generate_courses(request, tools)를 부른다.
- 모양을 바꾸려면 contract-change 절차를 따른다.

## 흐름 (기획서 4-1)
1. 조건 정리(코드): 요일, 귀가 기준 시각(귀가 시간과 막차 중 이른 쪽), 1인 예산, 일정 강도에 따른 장소 수, 전체 인원·일행 구성
2. 후보 거르기(코드): 그날 휴무인 장소를 먼저 빼고, status='검증완료'만 남긴다 (list_candidates)
3. 조합(LLM): 지역 1곳, 장소 수, 순서, 머무는 시간. 장소 구성이 서로 다른 코스 3개
4. 검증(validator): 실패 이유를 붙여 3으로 돌아간다 (최대 3회)
5. 3회(rules.json max_retries) 안에 못 맞추면 generate_courses는 PlanResult(ok=False, failures)만 돌려준다. 예시 코스 대체(fallback=true)는 서버 B7만 한다 (A4에서 만들지 않는다).
6. 통과한 코스에만 태그·미션을 붙인다 (tags-missions 스킬)

## 프롬프트 규칙 (prompts/course_planner_system.vN.md, 버전 번호 필수)
- list_candidates로 받은 place_id만 쓴다. 장소 이름을 지어내지 않는다.
- 코스마다 큰 관광지 1곳 + 덜 알려진 곳 1곳 이상을 섞는다 (숨은 명소 규칙).
- 코스마다 맛집·카페 1곳 (기획서 규칙). 검증완료 식당·카페가 모자란 지역이 있어서
  식사 장소 규칙은 docs/decisions.md 안건 2를 따른다 (빈칸이면 기본안).
- 시간·돈은 직접 계산하지 않고 get_travel, validate_plan 도구를 부른다.
- 3개는 장소 카테고리 구성이나 분위기가 다르게, 서로 장소가 절반 넘게 겹치지 않게 만든다.
- 일행 구성(남녀 인원)은 장소·미션 고르기에만 참고하고, 성별로 단정하는 문구는 쓰지 않는다.
- 실패 이유의 고칠 방법을 따른다: 마감에 걸린 장소는 순서를 앞으로, 휴무·예산·귀가로 떨어진 장소는 다른 후보로 바꾼다.
- 출력은 submit_plans 도구로만 한다.

## 모델
- 12/20 결정 대기 (Gemini / GPT) — docs/decisions.md를 따른다. LLM_MODEL 환경변수로만 받는다.
- 모델이 정해지면 complete_json은 그 모델 하나만 구현한다 (A1).
- 모델을 못 정했거나 키가 없으면 가짜 LLM으로 시작한다.

## few-shot
- 예시 코스는 지역마다 1개만 쓴다 (공주 4개, 부여 3개는 장소가 거의 같음).
- 홀드아웃(eval/cases.json)에 들어간 코스는 few-shot이나 튜닝에 쓰지 않는다.

## 기록
generations 테이블에 conditions, candidates, plans, checks, attempts, model, prompt_version, seed를 남긴다.

## 테스트
- pytest는 네트워크 없이. 가짜 LLM 응답으로 실패 → 재조합 → 통과 흐름
- LLM이 후보에 없는 place_id를 내면 버리고 다시 요청
- 3회 실패 시 ok=False와 실패 이유를 돌려줌 (대체는 B7 테스트에서 확인)
- 같은 조건, 다른 seed로 장소 구성이 다른 결과
- 실제 키 테스트는 @pytest.mark.live로 표시하고 CI에서 뺀다
- 평가 케이스(A8)마다 "통과해야 하는지" 정답도 적는다
