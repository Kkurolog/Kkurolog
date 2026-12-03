-- =====================================================================
-- 0009_import_usage.sql
-- 인터뷰 넣기: 파일마다 AI·임베딩을 부른 기록(토큰 수)을 남기는 칸 (backend/app/ingest/usage.py)
--
--   import_files.usage = [{step, model, input_tokens, output_tokens, at}, …]
--   step: scan(훑기) / analysis(분석) / embedding(공개할 때 임베딩). 부를 때마다 한 줄씩 쌓인다.
--   숫자만 남긴다 (원문·이름은 넣지 않는다). 공개한 뒤에도 남는다.
--   관리자 화면이 이 기록으로 어림 비용(달러)을 보여 준다 (가격표는 backend 코드에 있다).
--
-- 실행:  cd scripts && python run_sql.py ../supabase/migrations/0009_import_usage.sql
-- 다시 실행해도 괜찮다. 기존 데이터는 바뀌지 않는다 (지금까지 올린 파일은 빈 기록으로 시작한다).
-- 이 파일을 실행하기 전에도 backend 는 동작한다 (기록만 건너뛴다).
-- =====================================================================

alter table public.import_files add column if not exists usage jsonb not null default '[]'::jsonb;
