-- db/migrations/0007_trip_chat.sql — 여행 중 대화로 일정 바꾸기 (12/23, 이태희 요청).
-- 대화 글을 저장하는 칸은 만들지 않는다. 횟수와, 여행자가 아직 확인하지 않은 제안 하나만 둔다.
-- 두 번 적용해도 깨지지 않는다.

-- AI를 부른 횟수 (rules.json chat_max_per_trip까지)
alter table trips add column if not exists chat_count     int not null default 0;
-- 바꾼 횟수 (rules.json chat_change_max_per_trip까지). 같은 제안을 두 번 적용하지 않는 데도 쓴다
alter table trips add column if not exists change_count   int not null default 0;
-- 확인을 기다리는 제안: change_id, change_count, created_at, action, seq, from_seq, stops, seen
alter table trips add column if not exists pending_change jsonb;
-- 바꾼 뒤 남은 일정의 검증 결과와 그때 남은 교통비 예산: {check, budget}. 바꾼 적이 없으면 null
alter table trips add column if not exists current_check  jsonb;
