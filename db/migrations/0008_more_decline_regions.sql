-- db/migrations/0008_more_decline_regions.sql — 인구감소지역 단양·영주·청도·서천·장성·곡성·구례·임실·함안을 넣을 수 있게 한다.
-- 근거: 행정안전부 인구감소지역 지정 고시(2026-10-20 시행) 92곳에 아홉 곳 모두 있음
--       https://www.mois.go.kr/frt/sub/a06/b06/populationDecline/screen.do
--       매일 4편 이상 바로 오가는 일반열차가 있는 곳만 골랐다 (코레일 일반열차 시간표 2026.11.1).
-- 0005 위에 쌓는다. 이 파일은 DB가 값을 받게만 하고, 지역을 켜는 것은 packages/contracts/config/regions.json이다.
-- 두 번 적용해도 깨지지 않는다: 제약의 정의에 아홉 지역이 이미 있으면 건너뛰고, 없으면 지우고 다시 만든다.

do $$
declare
  c record;
  want text := $w$check (region in ('대전','공주','세종','부여','청주','논산','금산','옥천','영동','무주','김제',
    '보령','예산','정읍','남원','밀양','제천','안동','통영',
    '단양','영주','청도','서천','장성','곡성','구례','임실','함안'))$w$;
begin
  for c in
    select * from (values
      ('places', 'places_region_chk'),
      ('transit_routes', 'transit_routes_region_chk')
    ) as t(tbl, name)
  loop
    if exists (select 1 from pg_constraint
               where conname = c.name
                 and pg_get_constraintdef(oid) like '%단양%영주%청도%서천%장성%곡성%구례%임실%함안%') then
      continue;
    end if;
    execute format('alter table %I drop constraint if exists %I', c.tbl, c.name);
    execute format('alter table %I add constraint %I %s', c.tbl, c.name, want);
  end loop;
end
$$;
