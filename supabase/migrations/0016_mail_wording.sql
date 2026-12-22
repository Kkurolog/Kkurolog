-- 멘토 메일 문구를 스팸함에 덜 들어가게 바꾼다 (2026-12)
-- 멘토 Gmail 스팸함에 문의 메일이 들어간 일이 있었다. 보낸 사람 인증(SPF·DKIM·DMARC)은 모두 통과했으므로
-- 원인은 보낸 계정 평판과 메일 내용 쪽이다. 그중 내용에서 피싱 메일처럼 보이는 표현('반드시', 느낌표, 재촉)을 뺀다.
--   python scripts/run_sql.py ../supabase/migrations/0016_mail_wording.sql
--
-- - 표·칸은 바꾸지 않는다. mail_settings 두 값의 문구만 바꾼다.
-- - 관리자가 이미 다른 문구로 고쳤다면 건드리지 않는다 (예전 기본 문구 그대로일 때만 바꿈). 여러 번 실행해도 된다.
-- - 기본값은 backend/app/mail/mail_settings.py 의 DEFAULTS 와 같다.

update public.mail_settings
   set value = '답장을 보내실 때, 해당 메일 주소로 ''답장'' 기능을 활용해 보내주세요.'
 where key = 'mentorFooter'
   and value = '답장을 보내실 때, 반드시 해당 메일 주소로 ''답장'' 기능을 활용해 보내주세요!';

update public.mail_settings
   set value = '꾸로록으로 들어온 학생 문의에 아직 답장이 없어서 한 번 더 보내 드려요. 이 메일의 ''답장'' 버튼으로 회신해 주세요.'
 where key = 'mentorReminderIntro'
   and value = '열흘 전 꾸로록에 들어온 문의가 멘토님을 기다리고 있어요. 해당 메일의 ''답장'' 버튼으로 회신해 주세요!';
