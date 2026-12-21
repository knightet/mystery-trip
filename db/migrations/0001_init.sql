-- db/migrations/0001_init.sql — Secret Trip v0 (Supabase PostgreSQL 15+)
-- 근거: docs/schema_draft.md (12/20), docs/decisions.md 기본안 (안건 11: PostGIS 안 씀).
-- 두 번 적용해도 깨지지 않는다: 테이블·인덱스는 IF NOT EXISTS,
-- 제약은 DO 블록에서 pg_constraint를 보고 없을 때만 만든다. 정책(policy)은 만들지 않는다.
-- 카카오 좌표·이름·길찾기 칸, 사용자 위치·사진 칸은 만들지 않는다.

-- gen_random_uuid()는 PostgreSQL 13부터 기본 내장이라 pgcrypto 확장이 필요 없다.

-- updated_at 자동 갱신
create or replace function touch_updated_at() returns trigger
language plpgsql as $$
begin
  new.updated_at = now();
  return new;
end
$$;

-- 1. places (장소 풀) -------------------------------------------------------
create table if not exists places (
  id                uuid primary key default gen_random_uuid(),
  name              text not null,
  region            text not null,
  address           text,
  categories        text[] not null,
  hidden_level      smallint,
  indoor            boolean not null default false,
  local_shop        boolean not null default false,
  stay_min          int,
  fee_adult         int,
  lat               numeric(9,6),
  lng               numeric(9,6),
  coord_source      text,
  nearest_stop      text,
  tag_material      text,
  story             text,
  sub_tags          text[],
  companions        text[],
  activity_level    smallint,
  time_slots        text[],
  weather_sensitive boolean,
  reservation       text,
  kakao_place_id    text,
  kakao_place_url   text,
  open_all_year     boolean,
  status            text not null default '조사중',
  notion_status     text,
  confidence        text,
  source_url        text,
  checked_at        date,
  note              text,
  notion_url        text,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now()
);

-- 2. place_hours (운영시간, 한 행 = 문 여는 구간 하나) ------------------------
create table if not exists place_hours (
  id                    uuid primary key default gen_random_uuid(),
  place_id              uuid not null references places(id) on delete cascade,
  season                text not null,
  months                smallint[],
  weekdays              smallint[],
  includes_holidays     boolean not null default false,
  always_open           boolean not null default false,
  open_time             time,
  close_time            time,
  last_entry            time,
  last_entry_offset_min int,
  area                  text,
  raw_text              text,
  note                  text,
  source_url            text,
  checked_at            date,
  created_at            timestamptz not null default now(),
  updated_at            timestamptz not null default now()
);

-- 3. closure_rules (휴무 규칙) ------------------------------------------------
create table if not exists closure_rules (
  id               uuid primary key default gen_random_uuid(),
  place_id         uuid not null references places(id) on delete cascade,
  rule_type        text not null,
  weekday          smallint,
  nth_week         smallint[],
  month            smallint,
  month_days       smallint[],
  holiday_names    text[],
  holiday_scope    text,
  except_weekdays  smallint[],
  start_date       date,
  end_date         date,
  shift_if_holiday boolean not null default false,
  area             text,
  raw_text         text,
  note             text,
  source_url       text,
  checked_at       date,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now()
);

-- 4. holidays (공휴일) --------------------------------------------------------
create table if not exists holidays (
  date          date primary key,
  name          text not null,
  holiday_key   text not null,
  is_substitute boolean not null default false,
  source        text
);

-- 5. place_missions (미션 재료) ----------------------------------------------
create table if not exists place_missions (
  id                   uuid primary key default gen_random_uuid(),
  place_id             uuid not null references places(id) on delete cascade,
  mission_type         text not null,
  prompt               text not null,
  accepted_answers     text[],
  answer_verified      boolean not null default false,
  photo_check_question text,
  min_party            smallint,
  source_url           text,
  checked_at           date,
  created_at           timestamptz not null default now(),
  updated_at           timestamptz not null default now()
);

-- 6. transit_routes (대전 ↔ 지역 교통, seed) ----------------------------------
create table if not exists transit_routes (
  id                      uuid primary key default gen_random_uuid(),
  region                  text not null,
  direction               text not null,
  mode                    text not null,
  from_terminal           text not null,
  to_terminal             text not null,
  minutes                 int,
  fare                    int,
  fare_is_estimate        boolean not null default false,
  first_departure         time,
  last_departure          time,
  last_departure_next_day boolean not null default false,
  daily_count             int,
  headway_note            text,
  booking_recommended     boolean not null default false,
  booking_note            text,
  source_url              text,
  checked_at              date,
  note                    text,
  created_at              timestamptz not null default now(),
  updated_at              timestamptz not null default now()
);

-- 7. example_courses (예시 코스: few-shot, 대체 코스, 홀드아웃) ----------------
create table if not exists example_courses (
  id                uuid primary key default gen_random_uuid(),
  code              text not null,
  title             text not null,
  region            text not null,
  author            text,
  stops             jsonb not null,
  depart_note       text,
  return_note       text,
  budget_per_person int,
  party_size        int,
  last_validation   jsonb,
  fallback_ready    boolean not null default false,
  source_url        text,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now()
);

-- 8. generations (코스 생성 기록) ---------------------------------------------
create table if not exists generations (
  id             uuid primary key default gen_random_uuid(),
  request        jsonb not null,
  region         text,
  candidates     jsonb,
  plans          jsonb,
  checks         jsonb,
  attempts       int not null default 1,
  fallback       boolean not null default false,
  model          text,
  prompt_version text,
  seed           int,
  duration_ms    int,
  error_code     text,
  created_at     timestamptz not null default now()
);

-- 9. trips (여행 1회) ---------------------------------------------------------
create table if not exists trips (
  id                  uuid primary key default gen_random_uuid(),
  share_code          text not null,
  generation_id       uuid not null references generations(id),
  plan_index          smallint not null,
  reveal_mode         text not null,
  trip_date           date not null,
  male_count          smallint not null,
  female_count        smallint not null,
  status              text not null default 'READY',
  current_seq         int not null default 1,
  leave_last_place_by timestamptz,
  return_alert_at     timestamptz,
  created_at          timestamptz not null default now(),
  finished_at         timestamptz
);

-- 10. trip_steps (여행 단계: 위치·사진 칸 없음) -------------------------------
create table if not exists trip_steps (
  id                uuid primary key default gen_random_uuid(),
  trip_id           uuid not null references trips(id) on delete cascade,
  seq               int not null,
  place_id          uuid not null references places(id),
  status            text not null default 'LOCKED',
  planned_arrive_at timestamptz,
  planned_leave_at  timestamptz,
  tags              text[] not null default '{}',
  missions          jsonb not null default '[]'::jsonb,
  mission_result    text,
  stamp             boolean not null default false,
  arrive_method     text,
  opened_at         timestamptz,
  arrived_at        timestamptz,
  completed_at      timestamptz
);

-- 11. travel_cache (TMAP 24시간 미만 + 팀 측정값만. 카카오 금지) ---------------
create table if not exists travel_cache (
  id          uuid primary key default gen_random_uuid(),
  provider    text not null,
  from_key    text not null,
  to_key      text not null,
  mode        text not null,
  minutes     int not null,
  fare        int,
  distance_m  int,
  fetched_at  timestamptz not null default now(),
  expires_at  timestamptz
);

-- 12. eval_runs (홀드아웃 측정) ------------------------------------------------
create table if not exists eval_runs (
  id             uuid primary key default gen_random_uuid(),
  run_at         timestamptz not null default now(),
  model          text,
  prompt_version text,
  cases          jsonb not null,
  passed         int not null,
  total          int not null,
  fail_reasons   jsonb,
  note           text
);

-- 제약 (PostgreSQL에 ADD CONSTRAINT IF NOT EXISTS가 없어서 DO 블록으로) ------
do $$
declare
  c record;
begin
  for c in
    select * from (values
      ('places', 'places_region_chk',
       $c$check (region in ('대전','공주','세종','부여','청주'))$c$),
      ('places', 'places_status_chk',
       $c$check (status in ('검증완료','확인필요','조사중','제외'))$c$),
      ('places', 'places_notion_status_chk',
       $c$check (notion_status is null or notion_status in ('검증완료','확인필요','조사중','제외'))$c$),
      ('places', 'places_confidence_chk',
       $c$check (confidence is null or confidence in ('공식','업체','직접확인','비공식'))$c$),
      ('places', 'places_hidden_level_chk',
       $c$check (hidden_level is null or hidden_level between 1 and 3)$c$),
      ('places', 'places_coord_source_chk',
       $c$check (coord_source is null or coord_source in ('tourapi','manual'))$c$),
      ('places', 'places_coord_source_needed_chk',
       $c$check (lat is null or coord_source is not null)$c$),
      ('places', 'places_verified_needs_coords_chk',
       $c$check (status <> '검증완료' or (lat is not null and lng is not null))$c$),
      ('places', 'places_categories_count_chk',
       $c$check (cardinality(categories) between 1 and 2)$c$),
      ('places', 'places_categories_value_chk',
       $c$check (categories <@ array['역사·유산','전시·예술','자연·풍경','쉼·힐링','액티비티','맛집·카페','쇼핑·거리']::text[])$c$),
      ('places', 'places_fee_chk',
       $c$check (fee_adult is null or fee_adult >= 0)$c$),
      ('places', 'places_stay_chk',
       $c$check (stay_min is null or stay_min between 5 and 480)$c$),
      ('places', 'places_name_region_key',
       $c$unique (name, region)$c$),
      ('place_hours', 'place_hours_season_chk',
       $c$check (season in ('동절기','하절기','상시'))$c$),
      ('place_hours', 'place_hours_time_chk',
       $c$check (always_open or (open_time is not null and close_time is not null))$c$),
      ('closure_rules', 'closure_rules_type_chk',
       $c$check (rule_type in ('weekday','nth_weekday','month_days','fixed_date','holiday','after_holiday','named_holiday','date_range'))$c$),
      ('closure_rules', 'closure_rules_weekday_chk',
       $c$check (weekday is null or weekday between 1 and 7)$c$),
      ('closure_rules', 'closure_rules_scope_chk',
       $c$check (holiday_scope is null or holiday_scope in ('당일','연휴'))$c$),
      ('closure_rules', 'closure_rules_fields_chk',
       $c$check (
         (rule_type <> 'weekday' or weekday is not null) and
         (rule_type <> 'nth_weekday' or (weekday is not null and nth_week is not null)) and
         (rule_type <> 'month_days' or month_days is not null) and
         (rule_type <> 'fixed_date' or (month is not null and month_days is not null)) and
         (rule_type <> 'named_holiday' or holiday_names is not null) and
         (rule_type <> 'date_range' or (start_date is not null and end_date is not null)))$c$),
      ('holidays', 'holidays_key_chk',
       $c$check (holiday_key in ('new_year','seollal','chuseok','christmas','other'))$c$),
      ('place_missions', 'place_missions_type_chk',
       $c$check (mission_type in ('사진','찾기','퀴즈','구매·체험','기록','게임'))$c$),
      ('transit_routes', 'transit_routes_region_chk',
       $c$check (region in ('대전','공주','세종','부여','청주'))$c$),
      ('transit_routes', 'transit_routes_direction_chk',
       $c$check (direction in ('가는 편','오는 편'))$c$),
      ('transit_routes', 'transit_routes_mode_chk',
       $c$check (mode in ('시외버스','고속버스','KTX·열차','시내·광역버스','BRT','도시철도'))$c$),
      ('transit_routes', 'transit_routes_route_key',
       $c$unique (region, direction, mode, from_terminal, to_terminal)$c$),
      ('example_courses', 'example_courses_code_key',
       $c$unique (code)$c$),
      ('trips', 'trips_share_code_key',
       $c$unique (share_code)$c$),
      ('trips', 'trips_plan_index_chk',
       $c$check (plan_index between 0 and 2)$c$),
      ('trips', 'trips_reveal_mode_chk',
       $c$check (reveal_mode in ('FULL','PARTIAL','RANDOM'))$c$),
      ('trips', 'trips_status_chk',
       $c$check (status in ('READY','IN_PROGRESS','FINISHED'))$c$),
      ('trip_steps', 'trip_steps_seq_key',
       $c$unique (trip_id, seq)$c$),
      ('trip_steps', 'trip_steps_status_chk',
       $c$check (status in ('LOCKED','OPEN','ARRIVED','DONE','SKIPPED'))$c$),
      ('trip_steps', 'trip_steps_mission_result_chk',
       $c$check (mission_result is null or mission_result in ('PASSED','FAILED','SKIPPED'))$c$),
      ('trip_steps', 'trip_steps_arrive_method_chk',
       $c$check (arrive_method is null or arrive_method in ('BUTTON','GEO'))$c$),
      ('travel_cache', 'travel_cache_provider_chk',
       $c$check (provider in ('tmap','team'))$c$),
      ('travel_cache', 'travel_cache_mode_chk',
       $c$check (mode in ('도보','대중교통'))$c$),
      ('travel_cache', 'travel_cache_tmap_expiry_chk',
       $c$check (provider <> 'tmap' or (expires_at is not null and expires_at < fetched_at + interval '24 hours'))$c$),
      ('travel_cache', 'travel_cache_key',
       $c$unique (provider, from_key, to_key, mode)$c$)
    ) as t(tbl, name, def)
  loop
    if not exists (select 1 from pg_constraint where conname = c.name) then
      execute format('alter table %I add constraint %I %s', c.tbl, c.name, c.def);
    end if;
  end loop;
end
$$;

-- 인덱스 ---------------------------------------------------------------------
create index if not exists places_region_status_idx on places (region, status);
create index if not exists places_categories_idx on places using gin (categories);
create index if not exists place_hours_place_idx on place_hours (place_id);
create index if not exists closure_rules_place_idx on closure_rules (place_id);
create index if not exists place_missions_place_idx on place_missions (place_id);
create index if not exists transit_routes_region_idx on transit_routes (region, direction);
create index if not exists trip_steps_trip_idx on trip_steps (trip_id);
create index if not exists generations_created_idx on generations (created_at);

-- updated_at 트리거 (사람이 고치는 테이블) ------------------------------------
do $$
declare
  t text;
begin
  foreach t in array array['places','place_hours','closure_rules','place_missions','transit_routes','example_courses']
  loop
    execute format('drop trigger if exists %I on %I', t || '_touch', t);
    execute format('create trigger %I before update on %I for each row execute function touch_updated_at()',
                   t || '_touch', t);
  end loop;
end
$$;

-- RLS: 전부 켜고 공개 정책은 두지 않는다 (서버만 service role / DATABASE_URL로 접근) --
alter table places          enable row level security;
alter table place_hours     enable row level security;
alter table closure_rules   enable row level security;
alter table holidays        enable row level security;
alter table place_missions  enable row level security;
alter table transit_routes  enable row level security;
alter table example_courses enable row level security;
alter table generations     enable row level security;
alter table trips           enable row level security;
alter table trip_steps      enable row level security;
alter table travel_cache    enable row level security;
alter table eval_runs       enable row level security;

-- 점검 뷰: 지역별 검증완료 수 (지역 켜기 기준과 같이 본다) ---------------------
-- security_invoker: 뷰를 부르는 사람 권한으로 읽는다 (anon이 뷰로 우회하지 못하게).
create or replace view coverage_by_region with (security_invoker = true) as
select region,
       count(*) filter (where status = '검증완료')                                       as verified,
       count(*) filter (where status = '검증완료' and '맛집·카페' = any(categories))     as verified_food,
       count(*) filter (where status = '검증완료' and hidden_level = 1)                 as verified_anchor,
       count(*) filter (where status = '검증완료' and hidden_level in (2, 3))           as verified_hidden,
       count(*) filter (where status = '검증완료' and indoor)                           as verified_indoor,
       count(*) filter (where notion_status = '검증완료' and status <> '검증완료')     as waiting_coords,
       count(*) filter (where status = '검증완료' and open_all_year is null)            as verified_closure_unknown,
       count(*)                                                                         as total
from places
group by region;
