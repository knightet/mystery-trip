-- db/migrations/0004_transit_departures.sql — 교통편에 실제 출발 시각표를 넣을 칸.
-- 값은 db/seed/transit_timetable.json(출처·확인 날짜 포함)을 scripts/ingest/transit_timetable.py가 넣는다.
-- 모양: [{"at": "09:28", "min": 32, "fare": 2900, "kind": "무궁화", "days": "토"}]
--   min·fare·kind·days는 없을 수 있다. days가 없으면 매일, 있으면 그 요일에만 다닌다 ("월화수목금").
-- 비어 있으면(null) 시각표를 모르는 노선이다. 두 번 적용해도 깨지지 않는다.

alter table transit_routes add column if not exists departures jsonb;

do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'transit_routes_departures_chk') then
    alter table transit_routes add constraint transit_routes_departures_chk
      check (departures is null or jsonb_typeof(departures) = 'array');
  end if;
end
$$;
