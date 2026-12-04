"""
관리자 API 요청·응답 형식. 관리자 페이지(프론트)를 만들 때 frontend/src/lib 에 같은 모양의 타입을 만든다.
(학생 화면용 app/schemas.py 와 분리: 학생 응답에 관리자용 필드(메일 주소 등)가 섞이지 않게)
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

from app.mail.timeutil import KST

from app.ingest.card_labels import STATUS_MAX_CHARS

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


def _to_kst(moment: datetime) -> datetime:
    """시각을 한국 시간(+09:00)으로. Supabase 는 UTC(Z)로 돌려주지만 관리자에게는 한국 시간으로 보여 준다.
    시간대가 없는 값은 UTC 로 본다. 초 아래 자리는 버린다."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(KST).replace(microsecond=0)


# 관리자 응답의 모든 시각에 쓴다. 예: 2026-11-20T22:15:01+09:00
KstDatetime = Annotated[datetime, AfterValidator(_to_kst)]


class LoginRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=200)


class LoginResponse(BaseModel):
    token: str
    expires_at: KstDatetime


# ---------------------------------------------------------------- 문의
class InquiryItem(BaseModel):
    """관리자 화면 8개 항목 + 문의번호·멘토 ID·리마인드 시각."""

    id: str
    created_at: KstDatetime            # 보낸 일시
    mentor_id: str
    mentor_name: str | None         # 멘토 이름 (멘토가 지워졌으면 null)
    student_name: str               # 학생 이름
    student_email: str              # 학생 메일
    title: str                      # 메일 제목
    body: str                       # 메일 내용
    replied: bool                   # 멘토 답변 여부
    replied_at: KstDatetime | None     # 멘토 답변 일시 (첫 답장)
    reminded_at: KstDatetime | None    # 리마인드 보낸 시각


class InquiryPage(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[InquiryItem]


class ReplyItem(BaseModel):
    """멘토 답장 한 통의 처리 기록 (mail_replies)."""

    message_id: str
    inquiry_id: str | None
    from_email: str
    received_at: KstDatetime
    status: Literal["forwarded", "needs_review", "failed"]
    reason: str | None              # sender_mismatch(보낸 사람이 멘토 아님), empty_body(내용 없음) 등
    reply_text: str | None          # 학생에게 전달한 본문


class InquiryDetail(BaseModel):
    item: InquiryItem
    replies: list[ReplyItem]


class ReviewItem(ReplyItem):
    followup: bool = False          # true = 첫 왕복(멘토 첫 답장) 이후 대화에서 생긴 것. 본문(reply_text)은 저장 안 됨
    inquiry_title: str | None
    student_name: str | None
    mentor_id: str | None


class ReviewPage(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[ReviewItem]


# ---------------------------------------------------------------- 멘토
class AdminMentor(BaseModel):
    """관리자에게만 보이는 멘토 정보 (메일 주소 포함)."""

    id: str
    name: str
    exit_year: int | None
    career_paths: list[str]
    path_summary: str
    summary: str
    tags: list[str]
    topics: list[str]
    consent: bool                   # 멘토 참여 동의 (false 면 어디에도 안 보임)
    available: bool                 # 지금 문의를 받는지
    email: str | None
    person_id: str | None = None    # 연결된 인터뷰 인물 (people.id). 없으면 null
    status_short: str | None = None  # 멘토에 직접 적은 근황. 적혀 있으면 학생 화면에 이 값이 보인다 (비어 있으면 연결한 인물의 인터뷰 근황)
    created_at: KstDatetime | None = None  # 추가한 시각
    updated_at: KstDatetime | None = None  # 마지막으로 고친 시각 (관리자 목록의 기본 정렬)


class MentorCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    id: str = Field(..., pattern=r"^[a-z0-9][a-z0-9-]{0,49}$", description="예: mt-11. 정하면 바꾸지 않는다")
    name: str = Field(..., min_length=1, max_length=50)
    exit_year: int | None = Field(default=None, ge=1990, le=2100)
    career_paths: list[str] = Field(default_factory=list, max_length=20)
    path_summary: str = Field(default="", max_length=300)
    summary: str = Field(default="", max_length=1000)
    tags: list[str] = Field(default_factory=list, max_length=30)
    topics: list[str] = Field(default_factory=list, max_length=30)
    consent: bool = False
    available: bool = False
    email: str | None = Field(default=None, max_length=254, pattern=EMAIL_PATTERN)
    # 인터뷰 속 인물(people.id)과 같은 사람이면 연결한다 → 학생 화면의 멘토 소개 줄에 그 인물의 가장 최근 인터뷰 근황이 보인다
    person_id: str | None = Field(default=None, max_length=64, pattern=r"^p-[a-z0-9][a-z0-9-]{0,60}$")

    @field_validator("person_id", mode="before")
    @classmethod
    def _blank_person_is_none(cls, value):
        return None if isinstance(value, str) and not value.strip() else value

    # 근황 (학생 화면 소개 줄, 15자 이내 명사형). 적으면 이 값이 보이고, 비우면 연결한 인물의 인터뷰 근황이 보인다
    status_short: str | None = Field(default=None, max_length=STATUS_MAX_CHARS)

    @field_validator("status_short", mode="before")
    @classmethod
    def _blank_status_is_none(cls, value):
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("email", mode="before")
    @classmethod
    def _blank_email_is_none(cls, value):
        return None if isinstance(value, str) and not value.strip() else value


class MentorUpdate(BaseModel):
    """보낸 칸만 바꾼다. id 는 바꿀 수 없다. email·person_id 에 빈 글자나 null 을 보내면 그 값을 지운다."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=50)
    exit_year: int | None = Field(default=None, ge=1990, le=2100)
    career_paths: list[str] | None = Field(default=None, max_length=20)
    path_summary: str | None = Field(default=None, max_length=300)
    summary: str | None = Field(default=None, max_length=1000)
    tags: list[str] | None = Field(default=None, max_length=30)
    topics: list[str] | None = Field(default=None, max_length=30)
    consent: bool | None = None
    available: bool | None = None
    email: str | None = Field(default=None, max_length=254, pattern=EMAIL_PATTERN)
    # 인터뷰 속 인물(people.id)과 같은 사람이면 연결한다 → 학생 화면의 멘토 소개 줄에 그 인물의 가장 최근 인터뷰 근황이 보인다
    person_id: str | None = Field(default=None, max_length=64, pattern=r"^p-[a-z0-9][a-z0-9-]{0,60}$")

    @field_validator("person_id", mode="before")
    @classmethod
    def _blank_person_is_none(cls, value):
        return None if isinstance(value, str) and not value.strip() else value

    # 근황 (학생 화면 소개 줄, 15자 이내 명사형). 적으면 이 값이 보이고, 비우면 연결한 인물의 인터뷰 근황이 보인다
    status_short: str | None = Field(default=None, max_length=STATUS_MAX_CHARS)

    @field_validator("status_short", mode="before")
    @classmethod
    def _blank_status_is_none(cls, value):
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("email", mode="before")
    @classmethod
    def _blank_email_is_none(cls, value):
        return None if isinstance(value, str) and not value.strip() else value


# ---------------------------------------------------------------- 학생 질문 (ask_logs, 보기 전용)
QuestionAnswerType = Literal["answer", "no_evidence", "off_topic", "safety"]
QuestionRating = Literal["up", "down"]


class QuestionItem(BaseModel):
    """질문 기록 한 줄 (목록용). 이름 없이 저장된 기록이라 누가 물었는지는 어디에도 없다."""

    id: str
    created_at: KstDatetime
    # 질문 글. 민감 기록(sensitive)은 목록에서 가린다 → null. 상세를 열어야 보인다
    question: str | None
    is_follow_up: bool = False          # 앞 질문에 이어지는 질문이었는지
    answer_type: QuestionAnswerType
    route: str = ""                     # 어느 길로 끝났나 (search, fixed, emotional, crisis_regex, mentor, error …)
    fixed_reply: str | None = None      # 고정 문구로 답했으면 그 종류 (safety, T1, greeting, about:privacy, no_evidence …)
    topic_indirect: bool = False        # 주제를 직접 다룬 글이 없어 가까운 이야기로 답함
    temporary_error: bool = False       # 일시 오류 안내가 나감
    no_more: bool = False               # 이어지는 질문에 더 전할 이야기가 없었음
    sensitive: bool = False             # 위기 안내 또는 감정을 받아 주는 답변이 나간 줄
    rating: QuestionRating | None = None
    rating_reason: str | None = None
    total_ms: int | None = None


class QuestionPage(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[QuestionItem]


class RetrievedPost(BaseModel):
    """답변 모델에게 전달된 글 하나. 실명·원문 없이 글 번호와 별명만."""

    source_id: str
    nicknames: list[str] = Field(default_factory=list)  # 그 글의 선배 별명 (실명 아님)
    score: float | None = None          # 질문과의 유사도 (그 글에서 가장 높은 조각)
    tagged: bool = False                # 질문이 찾는 길·분야 태그가 맞는 선배의 글인지
    used: bool = False                  # 답변에 실제로 쓰였는지


class QuestionDetail(QuestionItem):
    """질문 기록 한 줄 전체. question 은 민감 기록이어도 여기서는 그대로 보여 준다."""

    standalone_question: str | None = None   # 이어지는 질문을 고쳐 쓴 것
    answer: str | None = None                # 모델이 쓴 답변 글 (고정 문구면 null → fixed_reply 를 본다)
    intent: str | None = None
    about_aspect: str | None = None
    question_type: str | None = None
    answer_format: str | None = None
    emotional_state: str | None = None
    user_context: str | None = None          # 학생이 스스로 밝힌 상황 요약
    posts: list[RetrievedPost] = Field(default_factory=list)   # 전달된 글 (점수 높은 순이 아니라 전달한 순서)
    hits: int | None = None                  # 검색에 걸린 조각 수
    tag_search: bool = False                 # 태그 검색을 썼는지
    career_paths: list[str] = Field(default_factory=list)      # 질문에서 뽑힌 길 태그 (code)
    career_fields: list[str] = Field(default_factory=list)     # 질문에서 뽑힌 분야 태그 (code)
    used_source_ids: list[str] = Field(default_factory=list)
    used_chunk_ids: list[str] = Field(default_factory=list)
    timings: dict[str, int] = Field(default_factory=dict)      # 단계별 ms: intent, retrieve, context, generate, total
    answer_model: str | None = None
    intent_model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    settings: dict = Field(default_factory=dict)               # 그때의 설정값 (top_k, max_posts …)
    rated_at: KstDatetime | None = None


class QuestionSummary(BaseModel):
    """기간 안의 요약 숫자. demo 줄은 빼고 센다 (supabase/migrations/0006_ask_logs_summary.sql)."""

    days: int | None                    # 최근 며칠인지 (null = 전체 기간)
    total: int                          # 질문 수 (모든 종류)
    searched: int                       # 선배 글을 찾은 질문 수 = 비율의 분모 (answer + no_evidence, 일시 오류 포함)
    answered: int                       # 선배 이야기로 답한 수
    no_evidence: int                    # 근거 부족 수 (일시 오류 제외)
    temporary_error: int                # 일시 오류 수
    topic_indirect: int                 # 주제를 직접 다루지 못한 답변 수
    unanswered: int                     # 답하지 못한 질문 수 (근거 부족 + 주제 간접 + 싫어요 + 일시 오류)
    answered_rate: float | None         # answered / searched (0~1). searched 가 0 이면 null
    no_evidence_rate: float | None      # no_evidence / searched
    thumbs_up: int
    thumbs_down: int
    crisis: int                         # 위기 안내 건수
    sensitive: int                      # 민감 기록 수
    median_ms: int | None               # 선배 이야기로 답한 질문의 응답 시간 중앙값 (ms)
    input_tokens: int
    output_tokens: int


# ---------------------------------------------------------------- 설정
class SettingItem(BaseModel):
    key: str
    value: str
    description: str


class SettingsUpdate(BaseModel):
    values: dict[str, str] = Field(..., min_length=1, max_length=50)
