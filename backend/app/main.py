"""
backend의 시작점. API 주소(라우트)를 정의한다.

실행:  uvicorn app.main:app --reload   (backend 폴더에서)
확인:  http://localhost:8000/docs  ← 브라우저에서 API를 직접 눌러볼 수 있다
"""

import os
import time

from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from app.asklog import recorder as ask_log

from app.asklog.feedback import save_feedback
from app.schemas import (
    AskRequest,
    AskResponse,
    ContactRequest,
    ContactResponse,
    FeedbackRequest,
    FeedbackResponse,
    Mentor,
    RecommendRequest,
    RecommendResponse,
)
from app.admin.imports import router as admin_imports_router
from app.admin.questions import router as admin_questions_router
from app.admin.router import router as admin_router
from app.mail.router import router as mail_router
from app.rate_limit import limit_ask, limit_feedback
from app.services.answer import answer_with_trace, is_crisis_followup, looks_like_crisis
from app.services.contact import deliver_contact_request
from app.services.mentors import get_mentor, list_mentors, recommend_mentors

# .env 파일이 있으면 환경변수로 읽어온다
load_dotenv()

app = FastAPI(title="꾸로록 API", version="0.1.0")

# CORS: 프론트엔드(다른 주소)에서 이 API를 호출할 수 있게 허용
frontend_origins = os.getenv("FRONTEND_ORIGINS", "http://localhost:3000").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in frontend_origins if origin.strip()],
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],  # 관리자 페이지: PATCH 멘토·설정 수정, PUT·DELETE 인터뷰 넣기
    allow_headers=["*"],
)

# Apps Script(메일 웹앱) → 백엔드 내부 API: /internal/mail/inbound, /internal/mail/reminders (app/mail/router.py)
app.include_router(mail_router)
# 관리자 페이지용 API: /admin/* (app/admin/router.py, 공용 비밀번호 ADMIN_PASSWORD 로그인)
app.include_router(admin_router)
# 관리자 '인터뷰 넣기': /admin/imports/* (app/admin/imports.py, txt 업로드 → AI 초안 → 검토 → 공개)
app.include_router(admin_imports_router)
# 관리자 '학생 질문': /admin/questions/* (app/admin/questions.py, 질문 기록 보기 전용)
app.include_router(admin_questions_router)


@app.get("/health")
@app.head("/health", include_in_schema=False)  # /docs 에는 GET 하나만 보이게
def health() -> dict[str, str]:
    """
    서버가 살아 있는지 확인용. DB·LLM을 부르지 않아 가볍다.
    UptimeRobot 무료 플랜은 GET이 아니라 HEAD로 핑을 보내므로 HEAD도 받는다.
    (HEAD를 안 받으면 405가 나서 UptimeRobot이 서버를 '다운'으로 표시한다)
    """
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest, http_request: Request, background: BackgroundTasks) -> AskResponse:
    """
    학생의 질문을 받아 답변과 출처를 돌려준다. 처리 순서가 중요하다:
      1. 입력 검사: FastAPI 가 이 함수가 불리기 전에 한다. 형식이 틀리면 422 (횟수에 세지 않음)
      2. 위기 신호 검사: 걸리면 횟수 제한과 상관없이 바로 상담 안내 (횟수에 세지 않음, API 비용 없음)
         위기 안내 바로 뒤의 짧은 말("응", "고마워")도 같다 (answer.is_crisis_followup)
      3. 호출 횟수 제한: 넘으면 429 (수치는 app/config.py, 이유는 app/rate_limit.py)
      4. 답변 만들기
      5. 질문 기록: 질문과 답변을 이름 없이 ask_logs 에 남긴다 (app/asklog). 답변을 보낸 뒤에 저장하므로
         저장이 느리거나 실패해도 답변에는 영향이 없다. IP·익명 ID(http_request)는 기록 쪽에 넘기지 않는다.
         같은 민감 판정(is_sensitive)을 응답의 sensitive 에도 넣는다 (프론트가 대화 제목을 중립으로 둔다).
    """
    started = time.perf_counter()
    # 위기 신호, 또는 위기 안내 바로 뒤의 짧은 말이면 answer_with_trace 가 바로 고정 안내를 돌려준다 (횟수에 세지 않음)
    if not (looks_like_crisis(request.question) or is_crisis_followup(request.question, request.previous_answer)):
        limit_ask(http_request)
    response, trace = answer_with_trace(
        request.question, request.previous_question, request.previous_answer, request.seen_source_ids,
        request.safety_notice_shown,
        request.crisis_notice_shown,
        request.more_hint_shown,
        request.previous_source_ids,
    )
    total_ms = round((time.perf_counter() - started) * 1000)
    # 민감한 답(위기·감정 안내 등)인지. 질문 기록과 같은 기준을 쓴다. 프론트는 이 대화의 제목에 학생 글을 쓰지 않는다
    response.sensitive = ask_log.is_sensitive(response, trace)
    response.log_id = ask_log.schedule(background, request.question, response, trace, total_ms)
    return response


@app.post("/ask/feedback", response_model=FeedbackResponse)
def ask_feedback(request: FeedbackRequest, http_request: Request) -> FeedbackResponse:
    """
    답변 아래 좋아요·싫어요를 그 답변의 기록(ask_logs)에 적는다. 다시 보내면 덮어쓴다 (싫어요 → 싫어요 + 이유).
    - 값이 틀리면 422 (rating 은 up/down, reason 은 정해진 4개, 좋아요에는 reason 없음)
    - 너무 자주 부르면 429 (/ask 와 같은 방식, 카운터는 따로)
    - 없는 기록 404 / 평가를 받지 않는 답변(위기·감정·고정 문구·일시 오류) 409 / 24시간 지난 기록 410 / DB 문제 502
    """
    limit_feedback(http_request)
    save_feedback(str(request.log_id), request.rating, request.reason)
    return FeedbackResponse(status="saved")


@app.get("/mentors", response_model=list[Mentor])
def mentors() -> list[Mentor]:
    """멘토 목록 (참여에 동의한 멘토만). 진로 탭·검색은 프론트에서 처리한다."""
    return list_mentors()


@app.post("/mentors/recommend", response_model=RecommendResponse)
def mentors_recommend(request: RecommendRequest) -> RecommendResponse:
    """질문에 맞는 멘토를 최대 3명 추천한다. (/ask 와 따로 부른다 → docs/DECISIONS.md)"""
    return recommend_mentors(request.question)


@app.post("/contact-requests", response_model=ContactResponse, status_code=201)
def contact_requests(request: ContactRequest) -> ContactResponse:
    """
    학생이 멘토에게 보내는 첫 연락을 받아 꾸로록이 전달한다. (MAIL_ENABLED=true 일 때만 실제 메일)
    - 입력 형식이 틀리면 422 (이메일 형식, 길이 등은 schemas.ContactRequest 가 검사)
    - 없는 멘토(또는 동의하지 않은 멘토)면 404
    - 지금 연락을 받지 않는 멘토면 409
    - (MAIL_ENABLED=true) 같은 메일로 너무 자주 보내면 429, 메일 발송 실패 503, 메일·DB 연결 문제 502
    """
    mentor = get_mentor(request.mentor_id)
    if mentor is None:
        raise HTTPException(status_code=404, detail="찾을 수 없는 멘토예요.")
    if not mentor.available:
        raise HTTPException(status_code=409, detail="이 선배는 지금 연락을 받지 않아요.")

    deliver_contact_request(request, mentor)
    return ContactResponse(status="delivered", message=f"{mentor.name} 선배에게 전달했어요.")
