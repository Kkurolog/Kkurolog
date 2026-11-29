"""
좋아요·싫어요 저장. POST /ask/feedback (app/main.py) 이 부른다.

- 학생이 답변 아래 버튼을 누르면, 그 답변의 기록(ask_logs 한 줄)에 평가를 적는다. 새 줄을 만들지 않는다.
- 누가 눌렀는지는 남기지 않는다 (기록 번호 log_id 만 받는다. IP·익명 ID 는 호출 횟수를 세는 데만 쓴다).
- 이유(reason)는 정해진 4개 가운데 고른 값만 받는다. 자유 입력은 없다 (개인정보·욕설이 들어올 길을 만들지 않는다).

받지 않는 경우
  404  없는 기록 번호 (기록이 꺼져 있거나 Supabase 키가 없을 때도 같다)
  409  평가를 받지 않는 답변 (위기·감정 안내, 인사·소개 같은 고정 문구, 일시 오류)
  410  오래된 기록 (FEEDBACK_WINDOW 가 지남)
  502  DB 연결 문제
화면은 어떤 실패든 조용히 넘어간다 (대화는 그대로 이어진다).
"""

from __future__ import annotations

import logging
from datetime import timedelta

from fastapi import HTTPException

from app.asklog import recorder
from app.asklog.config import ask_log_enabled
from app.mail import timeutil

logger = logging.getLogger("uvicorn.error")

# 답변을 받은 뒤 이 시간 안에만 평가를 받는다 (한참 지난 기록의 번호로 평가를 바꾸지 못하게)
FEEDBACK_WINDOW = timedelta(hours=24)
# 선배 이야기로 답한 경우와 근거 부족만 평가를 받는다 (화면도 이 두 경우에만 버튼을 보여 준다)
RATEABLE_ANSWER_TYPES = {"answer", "no_evidence"}

NOT_FOUND_MESSAGE = "평가할 답변을 찾지 못했어요."
NOT_RATEABLE_MESSAGE = "이 답변은 평가를 받지 않아요."
TOO_OLD_MESSAGE = "시간이 지나 평가를 받을 수 없어요."
STORE_ERROR_MESSAGE = "지금은 평가를 저장하지 못했어요."


def save_feedback(log_id: str, rating: str, reason: str | None) -> None:
    """기록에 평가를 적는다. 받을 수 없으면 HTTPException (위 표)."""
    try:
        store = recorder.get_store() if ask_log_enabled() else None
        if store is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND_MESSAGE)
        row = store.get_for_feedback(log_id)
        if row is None:
            raise HTTPException(status_code=404, detail=NOT_FOUND_MESSAGE)
        if row.get("answer_type") not in RATEABLE_ANSWER_TYPES or row.get("temporary_error") or row.get("sensitive"):
            raise HTTPException(status_code=409, detail=NOT_RATEABLE_MESSAGE)
        now = timeutil.now()
        if now - timeutil.parse_ts(row["created_at"]) > FEEDBACK_WINDOW:
            raise HTTPException(status_code=410, detail=TOO_OLD_MESSAGE)
        if not store.set_rating(log_id, rating, reason if rating == "down" else None, timeutil.to_iso(now)):
            raise HTTPException(status_code=404, detail=NOT_FOUND_MESSAGE)
    except HTTPException:
        raise
    except Exception as err:
        logger.warning("평가 저장 실패: %s %s", type(err).__name__, getattr(err, "code", ""))
        raise HTTPException(status_code=502, detail=STORE_ERROR_MESSAGE) from None
