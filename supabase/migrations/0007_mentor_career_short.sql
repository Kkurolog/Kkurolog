-- 멘토 '짧은 경력' 칸 추가 (학생 화면에서 멘토를 소개하는 한 줄: 멘토 찾아보기 편지봉투·채팅의 추천 카드·연락하기 창)
-- 단어형으로 짧게, 학교·회사 이름 없이. 예: '시각디자인 전공 · 스타트업 PM', '패션 브랜드 운영', 'IT 스타트업 개발자'
-- 비어 있으면('') 화면은 대신 path_summary(경로 한 줄 요약)를 보여준다. 그래서 값을 채우기 전에도 화면이 비지 않는다.
--
-- 실행: python scripts/run_sql.py supabase/migrations/0007_mentor_career_short.sql
-- 이 파일을 실행한 뒤에 backend 를 배포한다. (먼저 배포하면 관리자 화면에서 멘토를 추가·수정할 때 오류가 난다)
-- 여러 번 실행해도 괜찮다 (if not exists).

alter table public.mentors
  add column if not exists career_short text not null default '';

comment on column public.mentors.career_short is
  '짧은 경력 (단어형, 예: 시각디자인 전공 · 스타트업 PM). 학생 화면의 멘토 소개 한 줄. 비면 path_summary 를 대신 보여준다';
