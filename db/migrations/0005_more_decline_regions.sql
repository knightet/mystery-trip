-- db/migrations/0005_more_decline_regions.sql — 인구감소지역 보령·예산·정읍·남원·밀양·제천·안동·통영을 넣을 수 있게 한다.
-- 근거: 행정안전부 인구감소지역 지정 고시(2026-10-20 시행) 92곳에 여덟 곳 모두 있음
--       https://www.mois.go.kr/frt/sub/a06/b06/populationDecline/screen.do
--       대전에서 갈아타지 않고 가는 편·오는 편이 모두 있는 곳만 골랐다 (12/22 정리, 멀어도 넣음).
--       그날 갈 수 있는지는 요청마다 도착 가능 판정(apps/api/app/reachability.py)이 정한다.
-- 0003(영동·무주·김제) 위에 쌓는다. 이 파일은 DB가 값을 받게만 하고, 지역을 켜는 것은
-- packages/contracts/config/regions.json과 rules.json region_min_verified·region_min_food 기준이다.
-- 두 번 적용해도 깨지지 않는다: 제약의 정의에 여덟 지역이 이미 있으면 건너뛰고, 없으면 지우고 다시 만든다.

do $$
declare
  c record;
  want text := $w$check (region in ('대전','공주','세종','부여','청주','논산','금산','옥천','영동','무주','김제',
    '보령','예산','정읍','남원','밀양','제천','안동','통영'))$w$;
begin
  for c in
    select * from (values
      ('places', 'places_region_chk'),
      ('transit_routes', 'transit_routes_region_chk')
    ) as t(tbl, name)
  loop
    if exists (select 1 from pg_constraint
               where conname = c.name
                 and pg_get_constraintdef(oid) like '%보령%예산%정읍%남원%밀양%제천%안동%통영%') then
      continue;
    end if;
    execute format('alter table %I drop constraint if exists %I', c.tbl, c.name);
    execute format('alter table %I add constraint %I %s', c.tbl, c.name, want);
  end loop;
end
$$;
