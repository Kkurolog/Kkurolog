-- =====================================================================
-- 0005_ask_logs.sql
-- 학생 질문 기록: ask_logs (질문 1개 = 1줄) + 오래된 기록을 지우는 함수 purge_ask_logs
--
-- 왜: 학생이 실제로 무엇을 물었고 어디서 답을 못 했는지 알아야 검색·데이터·지시문을 고칠 수 있다.
--     (docs/DECISIONS.md 2026-11-29, 코드: backend/app/asklog/)
--     학생 질문으로 AI 모델을 학습시키는 것이 아니다. 사람이 기록을 보고 서비스를 고친다.
--
-- 실행:  cd scripts && python run_sql.py ../supabase/migrations/0005_ask_logs.sql
--        (또는 Supabase 대시보드 → SQL Editor 에 붙여넣고 Run)
-- 다시 실행해도 괜찮다 (if not exists / create or replace).
-- 다른 표와 이어져 있지 않아서 0001~0004 와 실행 순서가 상관없다.
--
-- 보안·개인정보 (다른 표와 같은 원칙)
-- - RLS 를 켜고 정책은 만들지 않는다 → anon·authenticated(학생 화면)는 아무것도 못 읽는다.
-- - service_role(backend)에게만 권한을 준다. 읽는 것은 관리자 로그인을 통과한 요청에서만 한다.
-- - 이름 없이 저장한다: IP, 브라우저 익명 ID, 이름·메일, 로그인 정보 칸이 아예 없다.
--   대화를 묶는 번호도 없다 → 한 학생의 질문들을 이어 볼 수 없다.
-- - 위기·감정 관련 대화도 저장한다 (sensitive = true). 관리자 화면은 이 줄을 목록에서 가려서 보여 준다.
-- =====================================================================

create table if not exists public.ask_logs (
  id                  uuid primary key default gen_random_uuid(),  -- 기록 번호 (/ask 응답의 log_id)
  created_at          timestamptz not null default now(),

  -- 질문 --------------------------------------------------------------
  question            text not null,                    -- 학생이 쓴 질문 글 (DB 에만 둔다. 로그·문서·PR 에 옮기지 않는다)
  is_follow_up        boolean not null default false,   -- 앞 질문에 이어지는 질문이었는지 ("더 자세히 알려줘")
  standalone_question text,                             -- 이어지는 질문을 혼자서도 뜻이 통하게 고쳐 쓴 것

  -- 어떻게 답했나 ------------------------------------------------------
  answer_type         text not null
                      check (answer_type in ('answer', 'no_evidence', 'off_topic', 'safety')),
  route               text not null default '',         -- 어느 길로 끝났나: crisis_regex / crisis_intent / crisis_generator /
                                                        --   emotional / listen_button / fixed / mentor / search / error / demo
  intent              text,                             -- 의도 분석 결과 (greeting, career_question, …). 분석 안 했으면 null
  about_aspect        text,                             -- 꾸로록 소개 질문이면 어느 측면 (privacy, who, …)
  question_type       text,                             -- 질문 유형 (how_to, choice, experience, mixed, compare)
  answer_format       text,                             -- 답의 모양 (paragraph, cards, mixed)
  emotional_state     text,                             -- 감정 단계 (T0~T5, none)
  user_context        text,                             -- 학생이 질문에서 스스로 밝힌 상황 요약 (예: '18세, 창업 준비 중')
  topic_indirect      boolean not null default false,   -- 주제를 직접 다룬 글이 없어 가까운 이야기로 답했는지
  temporary_error     boolean not null default false,   -- 검색·AI 호출 실패로 임시 안내가 나갔는지
  no_more             boolean not null default false,   -- 이어지는 질문에 더 전할 이야기가 없었는지
  sensitive           boolean not null default false,   -- 위기 안내 또는 감정을 받아 주는 답변이 나간 줄

  -- 답변 ---------------------------------------------------------------
  answer              text,                             -- 모델이 쓴 답변 글. 고정 문구로 답했으면 null
  fixed_reply         text,                             -- 고정 문구였으면 그 종류 (safety, T1, greeting, about:privacy, no_evidence, …)

  -- 검색 ---------------------------------------------------------------
  retrieval           jsonb,                            -- {hits, top_score, posts:[{source_id, score, tagged, nicknames}],
                                                        --  tag_search, career_paths, career_fields, excluded_seen}
  used_source_ids     text[] not null default '{}',     -- 답변에 실제로 쓴 글 번호
  used_chunk_ids      text[] not null default '{}',     -- 답변에 실제로 쓴 조각 번호

  -- 시간·비용 ----------------------------------------------------------
  total_ms            int,                              -- 질문을 받고 답을 돌려주기까지 (ms)
  timings             jsonb,                            -- 단계별 (ms): {intent, retrieve, context, generate, total}
  answer_model        text,                             -- 답변을 쓴 모델
  intent_model        text,                             -- 의도 분석 모델
  input_tokens        int,                              -- 입력 토큰 합계 (의도 분석 + 답변)
  output_tokens       int,                              -- 출력 토큰 합계
  usage               jsonb,                            -- 호출별 토큰 수: {intent:{model,input_tokens,output_tokens}, answer:{…}}
  settings            jsonb,                            -- 그때의 설정값 (top_k, max_posts, similarity_floor, 태그 자리 수, 모델 …)

  -- 평가 (좋아요/싫어요. 2단계에서 채운다) --------------------------------
  rating              text check (rating in ('up', 'down')),
  rating_reason       text check (rating_reason in ('not_relevant', 'too_shallow', 'hard_to_read', 'seems_wrong')),
  rated_at            timestamptz
);

create index if not exists ask_logs_created_at_idx on public.ask_logs (created_at desc);

alter table public.ask_logs enable row level security;
revoke all on public.ask_logs from anon, authenticated;
grant select, insert, update, delete on public.ask_logs to service_role;


-- 오래된 기록 지우기 -------------------------------------------------------
-- p_days 일보다 오래된 기록을 지우고, 지운 개수를 돌려준다.
-- ⚠️ 지금은 자동으로 부르지 않는다 (backend 의 ASK_LOG_RETENTION_DAYS 기본값이 0 = 꺼짐).
--    켜려면 backend 환경변수에 ASK_LOG_RETENTION_DAYS=180 처럼 넣는다 → 하루에 한 번 이 함수를 부른다.
--    직접 지우려면:  python run_sql.py --query "select public.purge_ask_logs(180)"
-- 실수로 전부 지우지 않게 1일 미만은 받지 않는다.
create or replace function public.purge_ask_logs(p_days int)
returns int
language plpgsql
security invoker
set search_path = public
as $$
declare
  v_deleted int;
begin
  if p_days is null or p_days < 1 then
    raise exception 'p_days must be 1 or more (got %)', p_days using errcode = 'KK010';
  end if;
  delete from public.ask_logs where created_at < now() - make_interval(days => p_days);
  get diagnostics v_deleted = row_count;
  return v_deleted;
end;
$$;

revoke execute on function public.purge_ask_logs(int) from public, anon, authenticated;
grant  execute on function public.purge_ask_logs(int) to service_role;
