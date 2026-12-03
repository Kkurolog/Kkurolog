-- =====================================================================
-- 0011_status_path_label.sql
-- 선배 카드의 '근황'과 '택한 길'을 데이터에 고정한다 (docs/DATA.md 1장·6장, backend/app/rag/cards.py)
--
--   택한 길 (인물마다)        people.path_label              예: "검정고시로 대학에 간 길" (8~16자 명사구)
--   근황 (글·인물 짝마다)     interview_status.status_at_interview  예: "대학 졸업 준비" (인터뷰 당시, 15자 이내)
--     - 같은 사람이 시기를 달리해 여러 번 인터뷰할 수 있어서 근황은 인물이 아니라 '이 글에서 이 사람'에 둔다
--     - 한 글에 졸업생이 여러 명이어도(공동 인터뷰) 사람마다 값을 둘 수 있다
--   둘 다 학교·회사·단체 이름을 넣지 않는다 (학생에게 선배 카드로 그대로 보인다)
--
-- 바꾸는 것
--   1. people.path_label 칸, interview_status 표 (새로 만들기만. 기존 데이터는 그대로)
--   2. match_chunks: 결과에 path_label, status_at_interview 두 칸을 더한다
--      (결과 칸이 바뀌어서 지우고 다시 만든다. 이 파일은 한 트랜잭션으로 실행되므로 함수가 없는 순간은 밖에서 보이지 않는다.
--       입력과 나머지 결과 칸·검색 조건·순서는 0001 과 같다)
--   3. publish_import: 인물의 path_label 과 글·인물의 근황을 함께 저장한다
--      - 새 인물: path_label 저장
--      - 이미 있는 인물: 검토 화면에서 path_label 을 적었으면 그 값으로 바꾼다 (비워 두면 기존 값 그대로)
--   공개 취소(unpublish_import, 0010)는 그대로 둔다: 글을 지우면 interview_status 줄도 같이 지워진다 (on delete cascade)
--
-- 실행:  cd scripts && python run_sql.py ../supabase/migrations/0011_status_path_label.sql
-- 다시 실행해도 괜찮다. 이 파일을 실행하기 전에도 backend 는 동작한다 (두 값이 없으면 지금처럼 AI 가 쓴 값을 쓴다).
-- =====================================================================

-- 1. 칸·표 ----------------------------------------------------------------
alter table public.people add column if not exists path_label text;

create table if not exists public.interview_status (
  source_id            text not null references public.sources(id) on delete cascade,
  person_id            text not null references public.people(id)  on delete cascade,
  status_at_interview  text not null,
  updated_at           timestamptz not null default now(),
  primary key (source_id, person_id)
);

alter table public.interview_status enable row level security;
revoke all on public.interview_status from anon, authenticated;
grant select, insert, update, delete on public.interview_status to service_role;


-- 2. 검색 함수 match_chunks (0001 과 같고 결과에 두 칸만 더함) ---------------
drop function if exists public.match_chunks(extensions.vector, int, text[], text[], text[]);

create function public.match_chunks(
  query_embedding       extensions.vector(1536),
  match_count           int    default 5,
  filter_career_paths   text[] default null,
  filter_career_fields  text[] default null,
  filter_topics         text[] default null
)
returns table (
  chunk_id       text,
  source_id      text,
  person_id      text,
  chunk_index    int,
  question       text,
  content        text,
  topics         text[],
  career_paths   text[],
  career_fields  text[],
  visibility     text,
  title          text,
  url            text,
  published_at   date,
  nickname       text,
  path_summary   text,
  similarity     float,
  path_label           text,
  status_at_interview  text
)
language sql
stable
security invoker
set search_path = public, extensions
as $$
  select
    c.id, c.source_id, c.person_id, c.chunk_index, c.question, c.content,
    c.topics, c.career_paths, c.career_fields, c.visibility,
    s.title, s.url, s.published_at,
    p.nickname, p.path_summary,
    1 - (c.embedding <=> query_embedding) as similarity,
    p.path_label, st.status_at_interview
  from public.chunks c
  join public.sources s on s.id = c.source_id
  join public.people  p on p.id = c.person_id
  left join public.interview_status st on st.source_id = c.source_id and st.person_id = c.person_id
  where c.embedding is not null
    and c.visibility in ('L1', 'L2', 'L3')          -- L0은 절대 내보내지 않음
    and s.visibility in ('L1', 'L2', 'L3')
    and (filter_career_paths  is null or c.career_paths  && filter_career_paths)
    and (filter_career_fields is null or c.career_fields && filter_career_fields)
    and (filter_topics        is null or c.topics        && filter_topics)
  order by c.embedding <=> query_embedding
  limit least(greatest(match_count, 1), 50);
$$;

revoke execute on function public.match_chunks(extensions.vector, int, text[], text[], text[])
  from public, anon, authenticated;
grant execute on function public.match_chunks(extensions.vector, int, text[], text[], text[])
  to service_role;


-- 3. 공개 함수 publish_import (0004 와 같고 path_label·근황 저장만 더함) -------
-- p_people 의 항목에 path_label, status_at_interview 가 더해진다 (둘 다 없어도 된다 = 예전 backend 와도 맞는다)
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
    else
      update public.people
         set source_ids = array(select distinct unnest(source_ids || array[v_source_id])),
             -- 검토 화면에서 택한 길을 적었으면 그 값으로 바꾼다. 비워 두면 기존 값 그대로
             path_label = coalesce(nullif(btrim(coalesce(p->>'path_label', '')), ''), path_label)
       where id = p->>'id';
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

  update public.import_files
     set status = 'published', source_id = v_source_id, raw_text = '',
         published_at = now(), updated_at = now()
   where id = p_import_id;

  return jsonb_build_object('source_id', v_source_id, 'people', v_people, 'chunks', v_chunks);
end;
$$;

revoke execute on function public.publish_import(text, jsonb, jsonb, jsonb) from public, anon, authenticated;
grant  execute on function public.publish_import(text, jsonb, jsonb, jsonb) to service_role;
