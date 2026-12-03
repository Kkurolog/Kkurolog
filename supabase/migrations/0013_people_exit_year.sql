-- 인물(people)에 엑시트(졸업) 연도 칸을 더한다.
-- 쓰는 곳: 관리자 '멘토 추가' 창에서 인터뷰 인물을 고르면 엑시트 연도를 미리 채운다 (mentors.exit_year 와 같은 뜻).
-- 값은 인터뷰 글에 연도가 적혀 있는 인물만 넣는다. 모르면 비워 둔다 (null).
-- 표에 칸 하나만 더한다. 기존 줄·함수는 바꾸지 않는다. 여러 번 실행해도 된다.

alter table public.people
  add column if not exists exit_year int;

do $$
begin
  if not exists (select 1 from pg_constraint where conname = 'people_exit_year_range') then
    alter table public.people
      add constraint people_exit_year_range check (exit_year is null or exit_year between 1990 and 2100);
  end if;
end $$;

comment on column public.people.exit_year is '엑시트(졸업) 연도. 모르면 null';
