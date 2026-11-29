-- =====================================================================
-- 0006_ask_logs_summary.sql
-- 관리자 화면 '학생 질문'의 요약 숫자를 계산하는 함수: ask_logs_summary(p_days)
--
-- 왜 DB 함수로: 중앙값·합계는 줄을 전부 backend 로 가져오지 않고 DB 에서 한 번에 세는 편이 빠르고 정확하다.
-- 쓰는 곳: backend/app/admin/questions.py 의 GET /admin/questions/summary
--
-- 실행:  cd scripts && python run_sql.py ../supabase/migrations/0006_ask_logs_summary.sql
-- 다시 실행해도 괜찮다 (create or replace). 0005_ask_logs.sql 다음에 실행한다.
--
-- 세는 규칙 (docs/DATA.md 7장, docs/DECISIONS.md 2026-11-29)
-- - demo 줄(route = 'demo': RAG 를 끈 채 로컬에서 한 테스트)은 모든 숫자에서 뺀다. 답변이 가짜 문구라 숫자를 흐린다.
-- - searched = 선배 글을 찾은 질문 = 답변 종류가 answer 또는 no_evidence (일시 오류 포함).
--   인사·꾸로록 소개·잡담·위기 안내는 여기에 넣지 않는다. '선배 이야기로 답한 비율'의 분모다.
-- - median_ms = 선배 이야기로 답한 질문(answer)의 응답 시간 중앙값. 고정 문구는 1초 안에 끝나서 섞으면 뜻이 없다.
-- - unanswered = 답하지 못한 질문 = 근거 부족 + 주제를 직접 다루지 못함 + 싫어요 + 일시 오류 (하나라도 해당).
-- - p_days 가 null 이면 전체 기간.
-- =====================================================================

create or replace function public.ask_logs_summary(p_days int default null)
returns jsonb
language sql
stable
security invoker
set search_path = public
as $$
  select jsonb_build_object(
    'total',           count(*),
    'searched',        count(*) filter (where answer_type in ('answer', 'no_evidence')),
    'answered',        count(*) filter (where answer_type = 'answer'),
    'no_evidence',     count(*) filter (where answer_type = 'no_evidence' and not temporary_error),
    'temporary_error', count(*) filter (where temporary_error),
    'topic_indirect',  count(*) filter (where topic_indirect),
    'unanswered',      count(*) filter (where answer_type = 'no_evidence' or topic_indirect
                                              or rating = 'down' or temporary_error),
    'thumbs_up',       count(*) filter (where rating = 'up'),
    'thumbs_down',     count(*) filter (where rating = 'down'),
    'crisis',          count(*) filter (where answer_type = 'safety'),
    'sensitive',       count(*) filter (where sensitive),
    'median_ms',       (percentile_cont(0.5) within group (order by total_ms)
                          filter (where answer_type = 'answer' and total_ms is not null))::int,
    'input_tokens',    coalesce(sum(input_tokens), 0),
    'output_tokens',   coalesce(sum(output_tokens), 0)
  )
  from public.ask_logs
  where route <> 'demo'
    and (p_days is null or created_at >= now() - make_interval(days => p_days));
$$;

revoke execute on function public.ask_logs_summary(int) from public, anon, authenticated;
grant  execute on function public.ask_logs_summary(int) to service_role;
