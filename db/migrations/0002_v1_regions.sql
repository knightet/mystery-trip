-- db/migrations/0002_v1_regions.sql — v1 지역 논산·금산·옥천을 places·transit_routes에 넣을 수 있게 한다.
-- 근거: docs/decisions.md·docs/spec.md "v1에서 논산·금산·옥천·천안·아산·보령 추가",
--       노션 보강안 2-3 (12/18 제안, 안건 7: 인구감소지역 논산·금산·옥천 먼저).
-- 지역을 켜는 것은 이 파일이 아니라 packages/contracts/config/regions.json ([contract] PR)과
-- rules.json region_min_verified·region_min_food 기준이다. 이 파일은 DB가 값을 받게만 한다.
-- 두 번 적용해도 깨지지 않는다: 제약의 정의가 이미 같으면 건너뛰고, 다르면 지우고 다시 만든다.

do $$
declare
  c record;
  want text := $w$check (region in ('대전','공주','세종','부여','청주','논산','금산','옥천'))$w$;
begin
  for c in
    select * from (values
      ('places', 'places_region_chk'),
      ('transit_routes', 'transit_routes_region_chk')
    ) as t(tbl, name)
  loop
    if exists (select 1 from pg_constraint
               where conname = c.name
                 and pg_get_constraintdef(oid) like '%논산%금산%옥천%') then
      continue;
    end if;
    execute format('alter table %I drop constraint if exists %I', c.tbl, c.name);
    execute format('alter table %I add constraint %I %s', c.tbl, c.name, want);
  end loop;
end
$$;
