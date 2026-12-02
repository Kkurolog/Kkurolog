-- =====================================================================
-- 0008_import_scan.sql
-- 인터뷰 넣기에 '훑기 → 원문 확인' 단계를 더한다 (backend/app/ingest/scan.py, docs/DATA.md 6장)
--
--   올리기 → scanning (AI 가 가리거나 빼야 할 곳을 찾는 중)
--          → cleaning (사람이 찾은 곳마다 처리를 고르는 중. scan 칸에 찾은 곳과 고른 처리를 둔다)
--          → analyzing → review → published   (여기부터는 0004 와 같다)
--
-- 바꾸는 것
--   1. import_files.status 에 'scanning', 'cleaning' 을 허용한다
--   2. import_files.scan (jsonb) 칸을 더한다. 원문 확인을 확정하면 backend 가 null 로 지운다
--      (가린 글자가 들어 있어서 오래 두지 않는다)
--
-- 번호가 0008 인 이유: 0007 은 아직 합치지 않은 멘토 작업(feat/mentor-career-short)이 쓴다.
-- 실행:  cd scripts && python run_sql.py ../supabase/migrations/0008_import_scan.sql
-- 다시 실행해도 괜찮다. 기존 데이터는 바뀌지 않는다.
-- 순서: 이 파일을 먼저 실행한 뒤에 backend 환경변수 IMPORT_SCAN_STAGE=true 를 켠다
--       (실행하지 않고 켜면 올리기가 실패한다: status 'scanning' 을 저장할 수 없다).
-- =====================================================================

alter table public.import_files add column if not exists scan jsonb;

alter table public.import_files drop constraint if exists import_files_status_check;
alter table public.import_files add constraint import_files_status_check
  check (status in ('scanning', 'cleaning', 'analyzing', 'review', 'published', 'failed'));
