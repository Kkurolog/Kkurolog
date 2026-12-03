-- =====================================================================
-- 0012_publish_update_person.sql
-- 인터뷰 넣기: 'DB에 있는 인물에 연결'할 때 이 인터뷰 내용으로 인물 정보를 갱신할 수 있게 한다
-- (backend/app/ingest/draft.py build_rows, docs/DATA.md 6장)
--
-- publish_import 의 '이미 있는 인물' 처리가 두 갈래가 된다 (p_people 항목의 update 값)
--   update = true  : 택한 길·진로 경로 한 줄을 보낸 값으로 바꾸고, 진로·분야 태그·상세·기관은 기존 값에 합친다.
--                    별명·실명은 그대로. 기준일(as_of_date)은 더 늦은 날짜로.
--                    그 인물의 모든 조각(예전 글 포함)의 career_paths·career_fields 복사본을 인물의 새 값에 맞춘다
--   update 없음/false : 인물 정보는 그대로, 이 글만 연결. 택한 길이 비어 있는 인물이면 그것만 채운다
--                    (0011 에서는 택한 길을 적으면 덮어썼다 → 이제 덮어쓰려면 update 를 켠다)
-- 새 인물·글·조각·근황 저장, 공개 취소(unpublish_import)는 그대로다.
--
-- 하지 않는 것: 예전 조각의 embed_text·임베딩 다시 만들기 (경로 요약이 바뀌어도 예전 조각의 검색용 글은 그대로다)
--               공개 취소로 인물 정보 갱신을 되돌리기 (되돌아가지 않는다)
--
-- 실행:  cd scripts && python run_sql.py ../supabase/migrations/0012_publish_update_person.sql
-- 다시 실행해도 괜찮다 (create or replace). 표와 데이터는 바뀌지 않는다 (함수 두 개만).
-- =====================================================================

-- 두 글자 목록을 합친다: 앞 목록 뒤에 뒤 목록을 붙이고 겹치는 것은 처음 것만 남긴다 (순서 유지)
create or replace function public.kk_merge_text_arrays(a text[], b text[])
returns text[]
language sql
immutable
as $$
  select coalesce(array_agg(x order by first_at), '{}')
    from (select x, min(o) as first_at
            from unnest(coalesce(a, '{}') || coalesce(b, '{}')) with ordinality as t(x, o)
           where x is not null and btrim(x) <> ''
           group by x) s;
$$;

revoke execute on function public.kk_merge_text_arrays(text[], text[]) from public, anon, authenticated;
grant  execute on function public.kk_merge_text_arrays(text[], text[]) to service_role;


-- 공개 함수 (0011 과 같고 '이미 있는 인물' 처리와 끝의 조각 태그 맞추기만 다르다) ---------------
create or replace function public.publish_import(
  p_import_id text,
  p_source    jsonb,
  p_people    jsonb,
  p_chunks    jsonb
) returns jsonb
language plpgsql
security invoker
set search_path = public, extensions
as $$
declare
  v_status text;
  v_source_id text := p_source->>'id';
  v_visibility text := coalesce(p_source->>'visibility', 'L1');
  p jsonb;
  c jsonb;
  v_people int := 0;
  v_chunks int := 0;
  v_updated text[] := '{}';  -- 정보를 갱신한 인물 id (끝에서 그 인물의 조각 태그를 맞춘다)
begin
  select status into v_status from public.import_files where id = p_import_id for update;
  if v_status is distinct from 'review' then
    raise exception 'import % is not in review (status=%)', p_import_id, coalesce(v_status, 'missing')
      using errcode = 'KK001';
  end if;

  insert into public.sources (id, title, url, published_at, source_type, site, visibility)
  values (
    v_source_id,
    p_source->>'title',
    coalesce(p_source->>'url', ''),
    nullif(p_source->>'published_at', '')::date,
    p_source->>'source_type',
    p_source->>'site',
    v_visibility
  );

  for p in select * from jsonb_array_elements(p_people) loop
    if (p->>'is_new')::boolean then
      insert into public.people (id, nickname, real_name, speaker_type, path_summary,
                                 career_paths, path_detail, career_fields, field_detail, organizations,
                                 as_of_date, is_mentor, source_ids, path_label)
      values (
        p->>'id',
        p->>'nickname',
        nullif(p->>'real_name', ''),
        p->>'speaker_type',
        p->>'path_summary',
        array(select jsonb_array_elements_text(p->'career_paths')),
        array(select jsonb_array_elements_text(p->'path_detail')),
        array(select jsonb_array_elements_text(p->'career_fields')),
        array(select jsonb_array_elements_text(p->'field_detail')),
        array(select jsonb_array_elements_text(p->'organizations')),
        nullif(p->>'as_of_date', '')::date,
        false,
        array[v_source_id],
        nullif(btrim(coalesce(p->>'path_label', '')), '')
      );
    elsif coalesce((p->>'update')::boolean, false) then
      -- 이 인터뷰 내용으로 인물 정보를 갱신한다 (검토 화면에서 '인물 정보 갱신'을 켠 연결. 최신 인터뷰일 때 쓴다)
      --   택한 길·진로 경로 한 줄: 보낸 값으로 바꾼다 (비어 있으면 그대로)
      --   진로·분야 태그, 상세, 기관: 기존 값 뒤에 합친다 (지우지 않는다)
      --   별명·실명: 건드리지 않는다.   기준일(as_of_date): 더 늦은 날짜로
      update public.people pe
         set source_ids    = public.kk_merge_text_arrays(pe.source_ids, array[v_source_id]),
             path_label    = coalesce(nullif(btrim(coalesce(p->>'path_label', '')), ''), pe.path_label),
             path_summary  = coalesce(nullif(btrim(coalesce(p->>'path_summary', '')), ''), pe.path_summary),
             career_paths  = public.kk_merge_text_arrays(pe.career_paths,  array(select jsonb_array_elements_text(coalesce(p->'career_paths',  '[]'::jsonb)))),
             path_detail   = public.kk_merge_text_arrays(pe.path_detail,   array(select jsonb_array_elements_text(coalesce(p->'path_detail',   '[]'::jsonb)))),
             career_fields = public.kk_merge_text_arrays(pe.career_fields, array(select jsonb_array_elements_text(coalesce(p->'career_fields', '[]'::jsonb)))),
             field_detail  = public.kk_merge_text_arrays(pe.field_detail,  array(select jsonb_array_elements_text(coalesce(p->'field_detail',  '[]'::jsonb)))),
             organizations = public.kk_merge_text_arrays(pe.organizations, array(select jsonb_array_elements_text(coalesce(p->'organizations', '[]'::jsonb)))),
             as_of_date    = greatest(pe.as_of_date, nullif(p->>'as_of_date', '')::date)
       where pe.id = p->>'id';
      if not found then
        raise exception 'person % not found', p->>'id' using errcode = 'KK002';
      end if;
      v_updated := v_updated || (p->>'id');
    else
      -- 인물 정보는 그대로 두고 이 글만 연결한다. 택한 길이 아직 없는 인물이면 그것만 채운다
      update public.people pe
         set source_ids = public.kk_merge_text_arrays(pe.source_ids, array[v_source_id]),
             path_label = coalesce(pe.path_label, nullif(btrim(coalesce(p->>'path_label', '')), ''))
       where pe.id = p->>'id';
      if not found then
        raise exception 'person % not found', p->>'id' using errcode = 'KK002';
      end if;
    end if;

    if btrim(coalesce(p->>'status_at_interview', '')) <> '' then
      insert into public.interview_status (source_id, person_id, status_at_interview)
      values (v_source_id, p->>'id', btrim(p->>'status_at_interview'))
      on conflict (source_id, person_id)
        do update set status_at_interview = excluded.status_at_interview, updated_at = now();
    end if;
    v_people := v_people + 1;
  end loop;

  for c in select * from jsonb_array_elements(p_chunks) loop
    insert into public.chunks (id, source_id, person_id, chunk_index, question, content, embed_text,
                               topics, topic_detail, career_paths, career_fields, speaker_type,
                               visibility, char_count, embedding, embedding_model)
    values (
      c->>'id',
      v_source_id,
      c->>'person_id',
      (c->>'chunk_index')::int,
      coalesce(c->>'question', ''),
      c->>'content',
      c->>'embed_text',
      array(select jsonb_array_elements_text(c->'topics')),
      array(select jsonb_array_elements_text(c->'topic_detail')),
      array(select jsonb_array_elements_text(c->'career_paths')),
      array(select jsonb_array_elements_text(c->'career_fields')),
      c->>'speaker_type',
      v_visibility,
      (c->>'char_count')::int,
      (c->>'embedding')::extensions.vector,
      c->>'embedding_model'
    );
    v_chunks := v_chunks + 1;
  end loop;

  -- 갱신한 인물: 그 인물의 모든 조각(예전 글 포함)에 복사해 둔 진로·분야 태그를 인물의 새 값에 맞춘다 (필터 검색이 어긋나지 않게).
  -- 조각의 검색용 글(embed_text)과 임베딩은 바꾸지 않는다 (예전 조각은 예전 경로 요약으로 만든 그대로다)
  if cardinality(v_updated) > 0 then
    update public.chunks c
       set career_paths = pe.career_paths, career_fields = pe.career_fields
      from public.people pe
     where pe.id = c.person_id and pe.id = any(v_updated);
  end if;

  update public.import_files
     set status = 'published', source_id = v_source_id, raw_text = '',
         published_at = now(), updated_at = now()
   where id = p_import_id;

  return jsonb_build_object('source_id', v_source_id, 'people', v_people, 'chunks', v_chunks);
end;
$$;

revoke execute on function public.publish_import(text, jsonb, jsonb, jsonb) from public, anon, authenticated;
grant  execute on function public.publish_import(text, jsonb, jsonb, jsonb) to service_role;
