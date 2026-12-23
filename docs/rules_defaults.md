# rules.json 기본값 (rules_defaults)

- 검증 규칙에 쓰는 숫자의 기본값과 출처다.
- 코드에는 숫자를 직접 쓰지 않는다. packages/contracts/config/rules.json에서만 읽는다.
- 상태: **모든 값 임소영 확인 필요.** 값은 역할대로 임소영(A)이 정한다. 아래는 이태희(B)가 제안한 기본값이다.
- 확인 시점: 2026-12-21(월) 12:00 계약 리뷰 (월요일 시작 전 준비 2-4).
- 12/20 점검(D4): 아래 두 표의 값은 모두 B2에서 rules.json에 넣는다. 키 이름 제안은 맨 아래 "키 이름" 표.

## 기본값 표

| 값 | 기본값 | 출처 | 비고 |
| --- | --- | --- | --- |
| 귀가 여유 | 막차 30분 전까지 일정 끝 | 기획서 4-2 3번 | 개발 타임라인의 20분은 쓰지 않는다 |
| 동절기 | 11~2월 | 장소 풀 운영시간 | 장소마다 값이 있으면 place_hours가 우선 |
| 입장 마감이 빈칸일 때 | 닫는 시각 60분 전 | 제안 (근거 문서 없음) | 확인 필요 |
| 식비 추정 | 한 끼 10,000원 | 제안 | 검증용. 카드에는 보이지 않는다 (9차 회의: 카드 비용 = 대중교통 + 이용료) |
| 환승 여유 | 10분 | B6 프롬프트 (시내버스 대기 10분) | |
| 도보 최대 | 1.2km | B6 프롬프트 | 넘으면 시내버스 추정 |
| 거리 보정 | 직선거리 × 1.3 | B6 프롬프트, 기획서 4-2 | |
| 도보 분속 | 70m/분 | B6 프롬프트 | |
| 일정 강도별 장소 수 | HARD 5 / NORMAL 4 / RELAXED 3 | 기획서 3-6 (제안, 확정 전) | config/intensity.json에 둠 |

## 같은 파일에 들어갈 수 있는 다른 값 (참고)

12/20 세팅 해결본 C 페이지의 rules.json 초안에 있는 값이다. 위 표에 없는 것만 적는다. 이것도 임소영 확인 필요.

| 값 | 초안 값 | 출처 |
| --- | --- | --- |
| 도착 판정 반경 | 100m | B9 프롬프트 |
| 재조합 최대 횟수 | 3회 | 기획서 4-1, 8-2 (제안) |
| 후보끼리 장소 겹침 상한 | 절반 (0.5) | 기획서 4-1 7단계 |
| 확인 안 된 식당 허용 | false | C 페이지 초안 기본값. 12/20 회의 안건 2 결과를 따름 |
| 대전 시내 요금 | 시내버스 1,500원, 도시철도 1,550원 | 기획서 5-1 |
| "놓치면 위험" 배차 기준 | 60분 이상 | 기획서 4-2 |
| 사진 판정 시간 초과 | 15초 | C 페이지 초안 (근거 문서 없음) |
| 코스 생성 시간 초과 | 60초 | B10 프롬프트 |

- C 페이지 초안의 키 이름 예: return_buffer_min, meal_estimate_per_person, estimate.detour_factor, estimate.walk_max_km, estimate.walk_m_per_min, estimate.bus_wait_min. 최종 키 이름은 B2(계약)에서 정한다.
- 입장 마감 기본값(60분)과 동절기 달(11~2월)에 대한 키는 C 페이지 초안에 없다. B2에서 추가한다.

## 키 이름 (B2 rules.json, 제안)

| 키 | 값 |
| --- | --- |
| return_buffer_min | 30 |
| winter_months | [11, 12, 1, 2] |
| last_entry_default_min | 60 |
| transfer_buffer_min | 10 |
| estimate.walk_max_km | 1.2 |
| estimate.detour_factor | 1.3 |
| estimate.walk_m_per_min | 70 |
| estimate.bus_walk_min | 15 |
| arrival_radius_m | 100 |
| max_retries | 3 |
| max_overlap_ratio | 0.5 |
| meal_allow_unverified | false |
| risky_headway_min | 60 |
| tmap_daily_cap | 10 |
| generate_timeout_sec | 60 |
| photo_judge_timeout_sec | 15 |
| reach_move_min | 30 (12/22 추가, 도착 가능 판정: 이동 한 번 어림값) |
| reach_move_min_low | 18 (12/22 추가, 이 값으로도 안 되면 그 지역을 뺀다) |
| ride_keep_min | 120 (12/23 추가, 차 타는 시간의 상한 = (일정 - 이 값) x 아래 %) |
| ride_share_near | 45 (12/23 추가, 이 안의 지역을 먼저 고른다) |
| ride_share_max | 60 (12/23 추가, 이보다 멀면 뺀다) |
| tags_timeout_sec | 20 |
| region_min_verified | 10 |
| region_min_food | 3 |

## 12/21 추가 (프롬프트 규칙 값, 임소영 확정)

출처: 기획서 3-6·4-1, 임소영 확정 12/21.

| 키 | 값 | 비고 |
| --- | --- | --- |
| meal_count_min | 1 | 코스에 맛집·카페 최소 개수 |
| lunch_start / lunch_end | "11:30" / "13:30" | 점심 시간대 |
| llm_transport_retries | 1 | 네트워크·시간 초과 재시도. max_retries(형식 오류·검사 실패 재요청)와 별개 |
| sunset_by_month | 11월 17:35, 12월 17:20, 1월 17:30, 2월 17:55 | 대전 좌표, 각 월 1일(월초) 기준. 1월 값은 월초 기준이라 1월 말은 17:50쯤. 12·1월은 임소영 확정, 11·2월은 KASI 일출몰 계산식으로 확인(2026-12-21, 대전, 월초) |
| sunset_default | "17:30" | 없는 달에 쓰는 값. 1월 값과 같은 17:30, 임소영 확정 12/21 |
| intensity.json stay_min_low/high | HARD 45/60, NORMAL 60/75, RELAXED 75/105 | 장소당 머무는 시간(분). 장소의 stay_min이 low보다 짧으면 그 값을 그대로 쓴다 (프롬프트 v4) |

## 12/22 추가 (카드 글·태그·사진 규칙 숫자, 코드에 있던 값을 옮김)

출처: 임소영(A) 코드의 기본값을 값 변경 없이 옮김. 스킬에 있는 두 값 말고는 근거 문서가 없는 A 제안이다.

| 키 | 값 | 비고 |
| --- | --- | --- |
| title_max_chars | 20 | 카드 제목 최대 글자 수 |
| summary_max_chars | 45 | 카드 한 줄 소개 최대 글자 수 |
| title_max_words | 6 | 카드 제목 최대 낱말 수 |
| summary_max_words | 18 | 카드 한 줄 소개 최대 낱말 수 |
| copy_max_retries | 2 | 카드 글 검사 실패 시 다시 부르는 횟수 |
| copy_deadline_margin_sec | 5 | 카드 글 마감 앞 여유(초) |
| copy_min_call_sec | 3 | 카드 글 호출 최소 시간(초) |
| tag_count | 3 | 장소마다 태그 목표 개수 (tags-missions 스킬 '3개 안팎') |
| tag_max | 5 | 태그 최대 개수 |
| tag_min | 2 | 태그 최소 개수 |
| tag_len_ko | 12 | 태그 최대 글자 수(ko) |
| tag_len_en | 28 | 태그 최대 글자 수(en) |
| tags_regen_max | 2 | 태그 다시 요청 횟수 (tags-missions 스킬 '최대 2회') |
| tags_deadline_margin_sec | 4 | tags_timeout_sec 앞 여유(초) |
| tags_min_call_sec | 3 | 태그 호출 최소 시간(초) |
| photo_deadline_margin_sec | 3 | photo_judge_timeout_sec 앞 여유(초) |
| photo_min_call_sec | 2 | 사진 판정 호출 최소 시간(초) |

## 12/22 추가 (코스 고르기 LLM 호출 시간)

출처: 이태희 제안. 호출 하나가 멈추면 전체 제한 60초를 다 써서 예시 코스가 나가던 문제. 근거 문서는 없다.

| 키 | 값 | 비고 |
| --- | --- | --- |
| course_call_timeout_sec | 25 | 코스 고르기·다시 고르기 호출 한 번의 제한(초). 넘으면 끊고 llm_transport_retries만큼 다시 부른다 |
| course_deadline_margin_sec | 5 | generate_timeout_sec 앞 여유(초) |
| course_min_call_sec | 3 | 호출 최소 시간(초). 남은 시간이 이보다 적으면 다시 부르지 않는다 |

## 12/23 추가 (코스 만드는 시간)

출처: 이태희 요청 (만드는 시간이 너무 길다). 근거 문서는 없고 12/22~23 배포 서버 기록 269건을 보고 정했다.

| 키 | 값 | 비고 |
| --- | --- | --- |
| ai_wait_sec | 20 | 코스 만들기에서 AI를 기다리는 시간(초). 넘으면 검증을 통과한 규칙 조합기·예시 코스로 채운다 |
| places_fresh_sec | 300 | 메모리에 둔 장소·교통편을 새것으로 보는 시간(초). 넘으면 있는 것으로 답하고 뒤에서 새로 읽는다 |
| places_keep_sec | 1800 | 메모리에 둔 장소·교통편을 쓰는 가장 긴 시간(초) |

## 12/23 추가 (대화로 일정 바꾸기)

출처: 이태희 제안값. 근거 문서는 없다.

| 키 | 값 | 비고 |
| --- | --- | --- |
| chat_message_max_chars | 200 | 여행자의 말 한 번 최대 글자 수. 계약 TripChatRequest.message와 같은 값 |
| chat_history_max_turns | 4 | 같이 보내는 지난 대화 최대 줄 수. 계약 TripChatRequest.history와 같은 값 |
| chat_timeout_sec | 15 | 말 알아듣기(AI)를 기다리는 시간(초). photo_judge_timeout_sec와 같은 값 |
| chat_deadline_margin_sec | 2 | chat_timeout_sec 앞에 남겨 둘 여유(초) |
| chat_min_call_sec | 3 | 대화 AI 호출 한 번에 줄 수 있는 최소 시간(초). 이보다 적으면 다시 부르지 않는다 |
| chat_max_per_trip | 30 | 여행 하나에서 AI에 말할 수 있는 횟수 |
| chat_change_max_per_trip | 5 | 여행 하나에서 일정을 바꿀 수 있는 횟수 |
| chat_candidates_try | 12 | 바꿀 장소를 찾을 때 검증해 보는 후보 수 |
| chat_proposal_ttl_min | 10 | 제안을 적용할 수 있는 시간(분) |
| chat_tags_timeout_sec | 10 | 바꾼 장소의 태그·미션을 기다리는 시간(초). 넘으면 준비된 문구 |
| chat_echo_max_chars | 60 | 알아들었다는 한 문장의 최대 글자 수 |

- plan_count는 넣지 않는다. 프롬프트는 서버의 CARD_COUNT로 채운다.

- 일정 강도별 장소 수는 config/intensity.json, 요금은 config/fares.json(또는 seed)에 둔다.

## 출처·충돌

출처 (노션, 읽기만 함):
- 월요일 시작 전 준비 + 프롬프트 보완점 (12/20 06:14 수정) 2-2 표
- 이태희 할 일 순서표 B2·B6·B9·B10 프롬프트 (12/20 수정)
- 세팅 해결본 C. Supabase SQL 스키마·seed·config 초안 (12/20 01:46 수정)
- Mystery Trip 최종 기획서 (12/18) 3-6, 4-1, 4-2, 5-1

충돌:
- 식비 추정: C 페이지 초안(12/20 01:46)은 1인 12,000원, 보완점 페이지(12/20 06:14)와 B2 프롬프트는 한 끼 10,000원. 더 최근인 10,000원을 기본값으로 씀. 두 값 모두 "근거 없는 임시값"이라 회의·임소영 확인 필요.
- 귀가 여유: 기획서 30분 vs 개발 타임라인 3-2의 20분 → 30분.
- 예산 검증에 식비를 넣을지 자체가 미정 (decisions.md 안건 6). 넣지 않기로 하면 식비 추정 값은 쓰지 않는다.
