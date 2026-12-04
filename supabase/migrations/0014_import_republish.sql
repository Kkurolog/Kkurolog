-- =====================================================================
-- 0014_import_republish.sql
-- 인터뷰 넣기 '수정': 공개한 글을 내리지 않고 고친 내용으로 바로 바꾼다 (backend/app/admin/imports.py, docs/DATA.md 6장)
--
-- republish_import(파일 번호, 글, 인물들, 조각들, 초안, 요약) 가 한 트랜잭션으로 하는 일
--   1. 지금 공개된 것을 내린다 (unpublish_import 그대로: 조각·글·근황을 지운다)
--   2. 고친 내용으로 다시 공개한다 (publish_import 그대로)
--   3. 고친 초안을 파일에 저장한다
--   중간에 하나라도 실패하면 아무것도 바뀌지 않는다 = 예전에 공개한 내용이 그대로 남는다.
--   학생 쪽에서 보면 글이 사라졌다 나타나는 틈이 없다.
--
-- 공개 취소 → 다시 공개와 다른 점 (잃지 않게 챙기는 것)
--   - 원문 주소(sources.url): 인터뷰 넣기에는 주소 칸이 없어서 공개 뒤에 따로 넣는다. 고친 글에 주소가 없으면 예전 주소를 그대로 쓴다
--   - 엑시트 연도(people.exit_year): 이 글이 새로 만든 인물은 줄이 지워졌다 다시 만들어진다. 예전 값을 다시 넣는다
--   - 이 글이 새로 만든 인물이 지워지지 않고 남는 경우 (다른 글이 연결됐거나 멘토에 연결됨):
--     새로 만들 수 없으므로 '인물 정보 갱신'으로 바꿔 넣는다 = 택한 길·경로 한 줄은 새 값으로, 태그·상세·기관은 합친다.
--     별명·실명은 바뀌지 않고, 지운 태그는 남는다 (그런 인물의 태그를 빼려면 DB 에서 직접)
--
-- 안전장치
--   - 공개된(published) 파일만. 아니면 KK003 (unpublish_import 가 검사)
--   - 글 번호는 파일 번호로 정해지는 'up-…' 만. 다른 번호를 보내면 KK004
--
-- 먼저 있어야 하는 것: 0010(unpublish_import), 0012(publish_import), 0013(people.exit_year)
-- 실행:  cd scripts && python run_sql.py ../supabase/migrations/0014_import_republish.sql
-- 다시 실행해도 괜찮다 (create or replace). 기존 표·함수·데이터는 바뀌지 않는다.
-- =====================================================================

create or replace function public.republish_import(
  p_import_id text,
  p_source    jsonb,
  p_people    jsonb,
  p_chunks    jsonb,
  p_draft     jsonb,
  p_summary   jsonb
) returns jsonb
language plpgsql
security invoker
set search_path = public, extensions
as $$
declare
  v_source_id text := 'up-' || substr(p_import_id, 5);
  v_old_url text;
  v_exit_years jsonb;
  v_source jsonb := p_source;
  v_people jsonb := '[]'::jsonb;
  v_person jsonb;
  p jsonb;
  v_removed jsonb;
  v_result jsonb;
begin
  if (p_source->>'id') is distinct from v_source_id then
    raise exception 'source id % does not belong to import %', p_source->>'id', p_import_id using errcode = 'KK004';
  end if;

  -- 파일 줄을 먼저 잠근다 (같은 파일을 두 사람이 동시에 고쳐 공개하지 못하게)
  perform 1 from public.import_files where id = p_import_id for update;

  -- 내리기 전에 기억해 둘 것
  select url into v_old_url from public.sources where id = v_source_id;
  select coalesce(jsonb_object_agg(pe.id, pe.exit_year), '{}'::jsonb) into v_exit_years
    from public.people pe
   where v_source_id = any(pe.source_ids) and pe.exit_year is not null;

  -- 1. 내린다 (공개된 파일이 아니면 여기서 KK003)
  v_removed := public.unpublish_import(p_import_id);

  -- 이 글이 새로 만든 인물인데 줄이 남아 있으면 (다른 글·멘토에 연결됨) 새로 만들지 않고 갱신한다
  for p in select * from jsonb_array_elements(p_people) loop
    v_person := p;
    if (p->>'is_new')::boolean and exists (select 1 from public.people pe where pe.id = p->>'id') then
      v_person := p || jsonb_build_object('is_new', false, 'update', true);
    end if;
    v_people := v_people || jsonb_build_array(v_person);
  end loop;

  -- 고친 글에 주소가 없으면 예전 주소를 그대로
  if coalesce(p_source->>'url', '') = '' and coalesce(v_old_url, '') <> '' then
    v_source := p_source || jsonb_build_object('url', v_old_url);
  end if;

  -- 2. 고친 내용으로 다시 공개한다
  v_result := public.publish_import(p_import_id, v_source, v_people, p_chunks);

  -- 다시 만들어진 인물의 엑시트 연도를 되살린다 (비어 있는 줄만)
  update public.people pe
     set exit_year = (v_exit_years->>pe.id)::int
   where v_exit_years ? pe.id and pe.exit_year is null;

  -- 3. 고친 초안을 저장한다
  update public.import_files
     set draft = p_draft, summary = p_summary, error = null, updated_at = now()
   where id = p_import_id;

  return v_result || jsonb_build_object('removed_chunks', coalesce(v_removed->'chunks', '0'::jsonb));
end;
$$;

revoke execute on function public.republish_import(text, jsonb, jsonb, jsonb, jsonb, jsonb) from public, anon, authenticated;
grant  execute on function public.republish_import(text, jsonb, jsonb, jsonb, jsonb, jsonb) to service_role;
