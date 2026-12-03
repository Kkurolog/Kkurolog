-- =====================================================================
-- 0010_import_unpublish.sql
-- 인터뷰 넣기 '공개 취소': 관리자 화면에서 공개한 글을 다시 내린다 (backend/app/admin/imports.py, docs/DATA.md 6장)
--
-- unpublish_import(파일 번호) 가 한 트랜잭션으로 하는 일 (중간에 실패하면 아무것도 바뀌지 않는다)
--   1. 이 파일이 공개한 글(sources)의 조각(chunks)을 모두 지운다
--   2. 인물(people)의 source_ids 에서 이 글 번호를 뺀다. 인물 줄은 지우지 않는다
--      (인물을 지우면 그 사람의 다른 글 조각까지 같이 지워지기 때문)
--      예외: 이 공개가 새로 만든 인물이고, 남은 글·조각·멘토 연결이 하나도 없으면 그 인물 줄을 지운다 (실명 칸이 남지 않게)
--   3. 글(sources)을 지운다
--   4. 파일을 '검토 필요'(review)로 되돌린다 → 초안을 고쳐 다시 공개하거나, 파일을 지울 수 있다
--      초안의 '개인정보 확인했음'(pii_checked)은 풀어 둔다 (다시 공개하려면 한 번 더 확인)
--
-- 안전장치
--   - 글 번호는 밖에서 받지 않는다. 파일 번호로 정해지는 'up-…' 글만 건드린다 (크롤링한 글은 건드릴 수 없다)
--   - 공개된(published) 파일만. 아니면 KK003
--   - 조각·글이 이미 없어도 오류 없이 상태만 되돌린다
--
-- 할 수 없는 것: 이미 학생에게 나간 답변(학생 브라우저의 대화, ask_logs 의 답변 글)은 그대로 남는다
--
-- 실행:  cd scripts && python run_sql.py ../supabase/migrations/0010_import_unpublish.sql
-- 다시 실행해도 괜찮다 (create or replace). 기존 표·함수·데이터는 바뀌지 않는다.
-- =====================================================================

create or replace function public.unpublish_import(p_import_id text)
returns jsonb
language plpgsql
security invoker
set search_path = public, extensions
as $$
declare
  v_status text;
  v_draft jsonb;
  v_source_id text := 'up-' || substr(p_import_id, 5);  -- 'imp-20261203-ab12cd' → 'up-20261203-ab12cd' (공개할 때와 같은 규칙)
  v_chunks int := 0;
  v_people int := 0;
  v_sources int := 0;
begin
  select status, draft into v_status, v_draft from public.import_files where id = p_import_id for update;
  if v_status is distinct from 'published' then
    raise exception 'import % is not published (status=%)', p_import_id, coalesce(v_status, 'missing')
      using errcode = 'KK003';
  end if;

  delete from public.chunks where source_id = v_source_id;
  get diagnostics v_chunks = row_count;

  update public.people
     set source_ids = array_remove(source_ids, v_source_id)
   where v_source_id = any(source_ids);

  -- 이 공개가 새로 만든 인물 가운데, 이제 아무 데도 쓰이지 않는 줄만 지운다
  delete from public.people pe
   where pe.id in (
           select d->>'person_id'
             from jsonb_array_elements(coalesce(v_draft->'people', '[]'::jsonb)) as d
            where d->>'role' = 'alumni' and d->>'link' = 'new' and coalesce(d->>'person_id', '') <> ''
         )
     and cardinality(pe.source_ids) = 0
     and not exists (select 1 from public.chunks c where c.person_id = pe.id)
     and not exists (select 1 from public.mentors m where m.person_id = pe.id);
  get diagnostics v_people = row_count;

  delete from public.sources where id = v_source_id;
  get diagnostics v_sources = row_count;

  -- '개인정보 확인했음'을 풀어 둔다: 다시 공개하려면 한 번 더 확인해야 한다 (누르기 한 번으로 다시 나가지 않게)
  update public.import_files
     set status = 'review', source_id = null, published_at = null, error = null, updated_at = now(),
         draft = case when draft is null then null else jsonb_set(draft, '{pii_checked}', 'false'::jsonb) end
   where id = p_import_id;

  return jsonb_build_object('source_id', v_source_id, 'chunks', v_chunks, 'people', v_people, 'sources', v_sources);
end;
$$;

revoke execute on function public.unpublish_import(text) from public, anon, authenticated;
grant  execute on function public.unpublish_import(text) to service_role;
