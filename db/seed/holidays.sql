-- db/seed/holidays.sql — 2026-12-01 ~ 2027-01-31 공휴일 (직접 입력. 특일 API는 v1)
-- 설·추석은 이 범위 밖이라 넣지 않는다. 12/31은 공휴일이 아니다.
insert into holidays (date, name, holiday_key, is_substitute, source) values
  ('2026-12-25', '기독탄신일(성탄절)', 'christmas', false, 'manual'),
  ('2027-01-01', '1월 1일(신정)',      'new_year',  false, 'manual')
on conflict (date) do nothing;
