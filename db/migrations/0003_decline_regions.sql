-- db/migrations/0003_decline_regions.sql — 인구감소지역 영동·무주·김제를 places·transit_routes에 넣을 수 있게 한다.
-- 근거: 행정안전부 인구감소지역 지정 고시(2026-10-20 시행) 92곳에 세 곳 모두 있음
--       https://www.mois.go.kr/frt/sub/a06/b06/populationDecline/screen.do
--       대전에서 가기 편한 순(12/22 정리): 영동(열차 하루 24회, 30분 안팎), 무주(대전복합 버스 하루 18회),
--       김제(서대전 열차 하루 15회, 70~93분).
-- 0002(논산·금산·옥천) 위에 쌓는다. 지역을 켜는 것은 이 파일이 아니라 packages/contracts/config/regions.json
-- ([contract] PR)과 rules.json region_min_verified·region_min_food 기준이다. 이 파일은 DB가 값을 받게만 한다.
-- 두 번 적용해도 깨지지 않는다: 제약의 정의에 세 지역이 이미 있으면 건너뛰고, 없으면 지우고 다시 만든다.

do $$
declare
  c record;
  want text := $w$check (region in ('대전','공주','세종','부여','청주','논산','금산','옥천','영동','무주','김제'))$w$;
begin
  for c in
    select * from (values
      ('places', 'places_region_chk'),
      ('transit_routes', 'transit_routes_region_chk')
    ) as t(tbl, name)
  loop
    if exists (select 1 from pg_constraint
               where conname = c.name
                 and pg_get_constraintdef(oid) like '%영동%무주%김제%') then
      continue;
    end if;
    execute format('alter table %I drop constraint if exists %I', c.tbl, c.name);
    execute format('alter table %I add constraint %I %s', c.tbl, c.name, want);
  end loop;
end
$$;
