-- 멘토(mentors)에 근황 칸을 더한다: 학생 화면의 멘토 소개 줄 (멘토 찾아보기 편지봉투·채팅 멘토 추천·연락하기 창).
-- 보이는 순서 (backend/app/services/mentors.py 의 _with_statuses)
--   1. 인터뷰 인물과 연결된 멘토(person_id)이고 그 인물에 인터뷰 근황이 있으면 → 그 근황 (interview_status, 선배 카드와 같은 말)
--   2. 아니면 → 이 칸 (status_short). 인터뷰가 없는 멘토가 직접 적는 값
--   3. 둘 다 없으면 → 경로 요약 (path_summary)
-- 12자 이내 명사형, 학교·회사 이름 없이 (길이는 backend 가 검사한다: app/ingest/card_labels.py 의 STATUS_MAX_CHARS).
-- 표에 칸 하나만 더한다. 기존 줄·함수는 바꾸지 않는다. 여러 번 실행해도 된다.

alter table public.mentors
  add column if not exists status_short text;

comment on column public.mentors.status_short is '멘토에 직접 적은 근황 (12자 이내). 연결한 인물에 인터뷰 근황이 있으면 그쪽이 먼저 보인다';
