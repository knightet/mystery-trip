-- db/migrations/0006_direct_routes.sql — 대전을 거치지 않고 바로 가는 차를 넣을 표 (12/23, 이태희 요청).
-- transit_routes는 대전 ↔ 지역만 담고 코드도 그렇게 읽는다. 섞이지 않게 표를 따로 둔다.
-- 서울은 출발·도착만 하는 곳이라(config/regions.json start_only) 이 표에만 나온다. 서울 ↔ 대전도 여기에 있다.
-- 값은 db/seed/direct_routes.json(출처·확인 날짜 포함)을 scripts/ingest/direct_routes.py가 통째로 넣는다.
-- departures 모양은 0004와 같다. 두 번 적용해도 깨지지 않는다.

create table if not exists direct_routes (
  id                      uuid primary key default gen_random_uuid(),
  from_region             text not null,
  to_region               text not null,
  mode                    text not null,
  from_terminal           text not null,
  to_terminal             text not null,
  minutes                 int not null,
  fare                    int,
  fare_is_estimate        boolean not null default false,
  first_departure         time,
  last_departure          time,
  last_departure_next_day boolean not null default false,
  daily_count             int,
  headway_note            text,
  departures              jsonb not null,
  source_url              text not null,
  checked_at              date not null,
  note                    text,
  created_at              timestamptz not null default now(),
  constraint direct_routes_regions_chk check (from_region <> to_region),
  constraint direct_routes_mode_chk check (mode in ('시외버스','고속버스','KTX·열차','시내·광역버스','BRT','도시철도')),
  constraint direct_routes_departures_chk check (jsonb_typeof(departures) = 'array'),
  constraint direct_routes_route_key unique (from_region, to_region, mode, from_terminal, to_terminal)
);

alter table direct_routes enable row level security;
