"""
질문 기록 만들기 + 저장. /ask (app/main.py) 한 곳에서만 부른다.
→ 위기 정규식, 인사 빠른 경로, demo 답변, 고정 문구, 검색 답변, 일시 오류가 모두 그곳을 지나므로 빠지는 길이 없다.
  (횟수 제한 429 로 막힌 요청은 답변이 없어서 기록하지 않는다.)
  성능 측정(scripts/eval_ask.py)은 /ask 를 거치지 않으므로 기록에 섞이지 않는다.

순서
  1. schedule(): 기록 번호(log_id)를 먼저 정하고, 표 한 줄을 만들어 '답변을 보낸 뒤에 저장'하도록 맡긴다.
     log_id 는 응답에 넣는다. 저장하지 않으면(꺼짐·키 없음) None.
     ⚠️ 번호를 먼저 주고 저장은 나중에 하므로, 저장이 실패하면 번호는 있는데 기록이 없을 수 있다.
        (좋아요/싫어요는 그때 "없는 기록"으로 조용히 처리한다)
  2. save(): 백그라운드에서 저장. 실패해도 학생의 답변과는 상관없다. 로그에는 오류 종류만 남긴다.

여기에 넘어오지 않는 것 = 저장되지 않는 것: IP, 브라우저 익명 ID, 앞 질문·앞 답변(previous_*), 이미 본 글 번호.
"""

from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import BackgroundTasks

from app.asklog.config import ask_log_enabled, retention_days
from app.asklog.store import get_store
from app.rag.models import AnswerTrace
from app.schemas import AskResponse

logger = logging.getLogger("uvicorn.error")

# 감정을 받아 주는 고정 안내 (T1 지속적 고통, T2 일시적 감정, T3 감정 + 의지). T5 는 "상담도 해 줘?"라는 서비스 질문이라 뺀다
SENSITIVE_EMOTIONS = {"T1", "T2", "T3"}


def is_sensitive(response: AskResponse, trace: AnswerTrace) -> bool:
    """
    민감 기록인지: 위기 안내(safety) 또는 감정을 받아 주는 답변이 나간 줄.
    저장은 똑같이 하고, 관리자 화면이 목록에서 글을 가려 보여 주는 데 쓴다.
    T4(감정 낱말이 붙은 진로 고민 → 선배 이야기로 답함)는 민감이 아니다. '답하지 못한 질문'에서 빠지면 안 된다.
    """
    if response.answer_type == "safety":
        return True
    if trace.route == "listen_button":  # "조금 더 이야기할래요" → 다음 말에 속마음이 온다
        return True
    if trace.route == "crisis_followup":  # 위기 안내 바로 뒤의 짧은 말 ("응", "코치님한테 말 못 해")
        return True
    return trace.route == "emotional" and trace.emotional_state in SENSITIVE_EMOTIONS


def retrieval_with_error(trace: AnswerTrace) -> dict | None:
    """
    검색 기록(retrieval 칸). 일시 오류로 끝났으면 어느 단계에서 어떤 종류의 오류였는지를 함께 넣는다
    (error_stage: build·retrieve·context·generate, error_type: 예 "httpx.ConnectError").
    오류 종류 이름만 넣는다. 오류 메시지는 넣지 않는다.
    """
    if trace.error_type is None:
        return trace.retrieval
    return {**(trace.retrieval or {}), "error_stage": trace.error_stage, "error_type": trace.error_type}


def build_row(log_id: str, question: str, response: AskResponse, trace: AnswerTrace, total_ms: int) -> dict:
    """표(ask_logs) 한 줄. 칸 설명은 supabase/migrations/0005_ask_logs.sql 과 docs/DATA.md 7장."""
    usage = {name: u.model_dump() for name, u in trace.usage.items()}
    answer_usage, intent_usage = trace.usage.get("answer"), trace.usage.get("intent")
    return {
        "id": log_id,
        "question": question,
        "is_follow_up": trace.is_follow_up,
        "standalone_question": trace.standalone_question,
        "answer_type": response.answer_type,
        "route": trace.route,
        "intent": response.intent,
        "about_aspect": response.about_aspect,
        "question_type": response.question_type,
        "answer_format": response.answer_format,
        "emotional_state": trace.emotional_state,
        "user_context": response.user_context,
        "topic_indirect": response.topic_indirect,
        "temporary_error": response.temporary_error,
        "no_more": response.no_more,
        "sensitive": is_sensitive(response, trace),
        # 고정 문구는 글을 다시 저장하지 않고 '어떤 고정 문구였는지'만 남긴다 (문구는 코드에 있다)
        "answer": None if trace.fixed_reply else response.answer,
        "fixed_reply": trace.fixed_reply,
        "retrieval": retrieval_with_error(trace),
        "used_source_ids": list(dict.fromkeys(s.interview_id for s in response.sources)),
        "used_chunk_ids": trace.used_chunk_ids,
        "total_ms": total_ms,
        "timings": trace.timings or None,
        "answer_model": answer_usage.model if answer_usage else None,
        # 규칙이 의도를 정했으면 "rule:bye" 처럼 판정 주체를, 분석 모델을 불렀으면 모델 이름을 적는다 (이 칸을 세는 코드는 없다)
        "intent_model": trace.intent_stage or (intent_usage.model if intent_usage else None),
        "input_tokens": sum(u.input_tokens for u in trace.usage.values()) if usage else None,
        "output_tokens": sum(u.output_tokens for u in trace.usage.values()) if usage else None,
        "usage": usage or None,
        "settings": trace.settings or None,
    }


def schedule(
    background: BackgroundTasks, question: str, response: AskResponse, trace: AnswerTrace, total_ms: int
) -> str | None:
    """기록을 '답변을 보낸 뒤'에 저장하도록 맡기고 log_id 를 돌려준다. 저장하지 않으면 None. 절대 오류를 내지 않는다."""
    try:
        if not ask_log_enabled():
            return None
        store = get_store()
        if store is None:  # Supabase 키 없음 (demo 모드)
            return None
        log_id = str(uuid.uuid4())
        background.add_task(save, store, build_row(log_id, question, response, trace, total_ms))
        return log_id
    except Exception as err:
        logger.warning("질문 기록 준비 실패 (답변은 정상): %s", type(err).__name__)
        return None


def save(store, row: dict) -> None:
    """백그라운드 저장. 로그에는 오류 종류만 남긴다 (질문 글·답변 글은 찍지 않는다)."""
    try:
        store.insert(row)
    except Exception as err:
        logger.warning("질문 기록 저장 실패 (답변은 정상): %s %s", type(err).__name__, getattr(err, "code", ""))
        return
    purge_if_due(store)


# ---------------------------------------------------------------------------
# 보관 기간 (지금은 꺼 둠: ASK_LOG_RETENTION_DAYS 기본 0)
# ---------------------------------------------------------------------------
KST = timezone(timedelta(hours=9))
_purge_lock = threading.Lock()
_last_purge_day = ""


def purge_if_due(store) -> None:
    """
    보관 기간이 켜져 있으면(ASK_LOG_RETENTION_DAYS > 0) 하루에 한 번, 그보다 오래된 기록을 지운다.
    따로 알람을 두지 않고 '기록을 저장한 김에' 확인한다. 기본값 0 에서는 아무것도 하지 않는다.
    """
    global _last_purge_day
    days = retention_days()
    if days <= 0:
        return
    today = datetime.now(KST).strftime("%Y%m%d")
    with _purge_lock:
        if _last_purge_day == today:
            return
        _last_purge_day = today
    try:
        removed = store.purge(days)
        logger.info("오래된 질문 기록 정리: %s일 지난 기록 %s건 삭제", days, removed)
    except Exception as err:
        logger.warning("오래된 질문 기록 정리 실패: %s", type(err).__name__)
