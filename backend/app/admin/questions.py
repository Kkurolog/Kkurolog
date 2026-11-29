"""
관리자 '학생 질문' API (/admin/questions/*). 모든 주소에 관리자 로그인 표가 필요하다 (auth.require_admin).
질문 기록(ask_logs, app/asklog)을 **보기만** 한다. 수정·삭제 주소는 없다.

| 주소                              | 하는 일                                                        |
| GET /admin/questions/summary     | 요약 숫자 (질문 수, 답한 비율, 근거 부족 비율, 평가, 응답 시간, 토큰, 위기) |
| GET /admin/questions             | 목록 (최신순, 필터, 쪽 나누기). 민감 기록의 질문 글은 가려서 준다          |
| GET /admin/questions/{id}        | 상세 (질문, 답변, 전달된 글과 점수, 쓴 글, 걸린 시간, 토큰, 평가)         |

- MAIL_ENABLED 와 상관없다. SUPABASE_URL·SUPABASE_KEY 와 ADMIN_PASSWORD 만 있으면 된다.
- 이름 없이 저장된 기록이라 응답 어디에도 누가 물었는지는 없다. 그래도 학생의 말이므로 로그에 찍지 않는다.
- demo 줄(RAG 를 끈 채 로컬에서 한 테스트)은 목록·요약에서 뺀다 (저장소·DB 함수가 거른다).
"""

from __future__ import annotations

import logging
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from app.admin.auth import require_admin
from app.admin.models import (
    QuestionAnswerType,
    QuestionDetail,
    QuestionItem,
    QuestionPage,
    QuestionRating,
    QuestionSummary,
    RetrievedPost,
)
from app.asklog import recorder
from app.mail import timeutil
from app.mail.store import StoreError

logger = logging.getLogger("uvicorn.error")

router = APIRouter(prefix="/admin/questions", tags=["admin-questions"], dependencies=[Depends(require_admin)])

UNAVAILABLE = "질문 기록을 불러오지 못했어요. 잠시 후 다시 시도해 주세요."
NOT_CONFIGURED = "질문 기록 저장소(Supabase)가 설정되지 않았어요."

ALLOWED_DAYS = (7, 30)


def _days(days: int | None) -> int | None:
    """기간은 최근 7일·30일·전체(생략)만 받는다."""
    if days is not None and days not in ALLOWED_DAYS:
        raise HTTPException(status_code=422, detail="기간(days)은 7 또는 30만 쓸 수 있어요. 전체 기간은 생략해 주세요.")
    return days


def _store():
    store = recorder.get_store()
    if store is None:
        raise HTTPException(status_code=503, detail=NOT_CONFIGURED)
    return store


def _store_error(err: StoreError) -> HTTPException:
    logger.error("관리자 학생 질문 API Supabase 오류: %s", err)
    return HTTPException(status_code=502, detail=UNAVAILABLE)


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


# ---------------------------------------------------------------- 요약 (주의: /{log_id} 보다 먼저 있어야 한다)
@router.get("/summary", response_model=QuestionSummary)
def questions_summary(days: int | None = Query(default=None, description="최근 7일 또는 30일. 생략하면 전체 기간")) -> QuestionSummary:
    days = _days(days)
    store = _store()
    try:
        counts = store.summary(days)
    except StoreError as err:
        raise _store_error(err) from None
    number = lambda key: int(counts.get(key) or 0)  # noqa: E731
    searched, answered, no_evidence = number("searched"), number("answered"), number("no_evidence")
    return QuestionSummary(
        days=days,
        total=number("total"),
        searched=searched,
        answered=answered,
        no_evidence=no_evidence,
        temporary_error=number("temporary_error"),
        topic_indirect=number("topic_indirect"),
        unanswered=number("unanswered"),
        # 분모는 '선배 글을 찾은 질문'이다 (인사·소개·잡담·위기 안내는 뺀다)
        answered_rate=_rate(answered, searched),
        no_evidence_rate=_rate(no_evidence, searched),
        thumbs_up=number("thumbs_up"),
        thumbs_down=number("thumbs_down"),
        crisis=number("crisis"),
        sensitive=number("sensitive"),
        median_ms=counts.get("median_ms"),
        input_tokens=number("input_tokens"),
        output_tokens=number("output_tokens"),
    )


# ---------------------------------------------------------------- 목록
@router.get("", response_model=QuestionPage)
def questions(
    days: int | None = Query(default=None, description="최근 7일 또는 30일. 생략하면 전체 기간"),
    answer_type: QuestionAnswerType | None = Query(default=None, description="답변 종류. 생략하면 전체"),
    rating: QuestionRating | None = Query(default=None, description="down=싫어요만, up=좋아요만. 생략하면 전체"),
    unanswered: bool = Query(default=False, description="true=답하지 못한 질문만 (근거 부족·주제 간접·싫어요·일시 오류)"),
    include_sensitive: bool = Query(default=False, description="true=민감 기록도 포함 (질문 글은 가려서 준다)"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> QuestionPage:
    days = _days(days)
    store = _store()
    since = timeutil.to_iso(timeutil.now() - timedelta(days=days)) if days else None
    try:
        rows, total = store.list_logs(
            since=since,
            answer_type=answer_type,
            rating=rating,
            unanswered=unanswered,
            include_sensitive=include_sensitive,
            offset=(page - 1) * page_size,
            limit=page_size,
        )
    except StoreError as err:
        raise _store_error(err) from None
    # 민감 기록은 목록에서 질문 글을 가린다 (화면이 아니라 여기서 지운다 → 목록 응답에는 아예 없다)
    items = [QuestionItem(**{**row, "question": None if row.get("sensitive") else row.get("question")}) for row in rows]
    return QuestionPage(total=total, page=page, page_size=page_size, items=items)


# ---------------------------------------------------------------- 상세
def _posts(row: dict) -> list[RetrievedPost]:
    """전달된 글: 글 번호·별명·점수 (기록에 원문·실명은 없다). 답변에 실제로 쓴 글이면 used."""
    retrieval = row.get("retrieval") or {}
    used = set(row.get("used_source_ids") or [])
    return [
        RetrievedPost(
            source_id=str(post.get("source_id", "")),
            nicknames=[str(n) for n in post.get("nicknames") or []],
            score=post.get("score"),
            tagged=bool(post.get("tagged")),
            used=post.get("source_id") in used,
        )
        for post in retrieval.get("posts") or []
    ]


@router.get("/{log_id}", response_model=QuestionDetail)
def question_detail(log_id: UUID) -> QuestionDetail:
    store = _store()
    try:
        row = store.get_log(str(log_id))
    except StoreError as err:
        raise _store_error(err) from None
    if not row:
        raise HTTPException(status_code=404, detail="기록을 찾을 수 없어요.")
    retrieval = row.get("retrieval") or {}
    return QuestionDetail(
        **{key: value for key, value in row.items() if key in QuestionDetail.model_fields and value is not None},
        posts=_posts(row),
        hits=retrieval.get("hits"),
        tag_search=bool(retrieval.get("tag_search")),
        career_paths=retrieval.get("career_paths") or [],
        career_fields=retrieval.get("career_fields") or [],
    )
