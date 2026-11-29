"""
질문 기록 설정 (환경변수). 요청마다 읽는다 (테스트에서 바꾸기 쉽게, app/mail/config.py 와 같은 방식).

| 이름                    | 뜻                                                                          |
| ASK_LOG_ENABLED        | 질문·답변을 ask_logs 에 저장할지. 기본 true. false 로 두면 저장하지 않는다       |
| ASK_LOG_RETENTION_DAYS | 며칠 지난 기록을 자동으로 지울지. 기본 0 = 지우지 않는다 (자동 삭제 꺼짐)        |
| SUPABASE_URL / KEY     | 저장할 곳 (RAG·메일과 같은 값). 없으면 오류 없이 저장만 건너뛴다 (demo 모드)     |
"""

import os

_FALSE = {"0", "false", "no", "off"}


def ask_log_enabled() -> bool:
    """기본은 켜짐. ASK_LOG_ENABLED=false 일 때만 끈다."""
    return os.getenv("ASK_LOG_ENABLED", "true").strip().lower() not in _FALSE


def retention_days() -> int:
    """
    보관 기간(일). 0 이면 자동으로 지우지 않는다 (지금 기본값: 꺼 둠, docs/DECISIONS.md 2026-11-29).
    켜려면 ASK_LOG_RETENTION_DAYS=180 처럼 넣는다 → 하루에 한 번, 그보다 오래된 기록을 지운다 (recorder.purge_if_due).
    """
    try:
        return max(0, int(os.getenv("ASK_LOG_RETENTION_DAYS", "0")))
    except ValueError:
        return 0
