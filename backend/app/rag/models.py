"""
RAG 안에서 주고받는 데이터 모양. (API 응답 모양은 app/schemas.py 에 따로 있다)

- Chunk          : 검색 단위 하나 (글을 자른 조각). Supabase 검색 함수 match_chunks 결과 한 줄과 같다
- ScoredChunk    : 검색 결과 = chunk + 유사도 점수
- GeneratorOutput: Claude 가 돌려주는 구조화 출력 {answer_type, headline, compare, cards, closing}
- RagCard / RagStructured: 근거 검증을 통과한 카드형 답변
- RagSource      : 답변에 실제로 쓴 출처 하나 (공개 등급 규칙을 적용한 뒤)
- RagAnswer      : 파이프라인의 최종 결과 → app/rag/adapter.py 가 /ask 응답으로 바꾼다
- Usage / AnswerTrace: 질문 기록(ask_logs)에 남길 토큰 수와 처리 과정. API 응답에는 나가지 않는다 (app/asklog/)

테이블 구조는 supabase/migrations/0001_experience_tables.sql (sources / people / chunks) 를 따른다.
조각을 만드는 건 scripts/chunk_gschool.py, build_dataset.py 이고, backend 는 읽기만 한다.
"""

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas import AnswerType

Visibility = Literal["L0", "L1", "L2", "L3"]


class Usage(BaseModel):
    """모델을 한 번 불렀을 때 쓴 토큰 수 (Anthropic 응답의 usage). 질문 기록에 남긴다."""

    model: str | None = None  # 실제로 답한 모델 이름
    input_tokens: int = 0
    output_tokens: int = 0


def usage_from(response: object, model: str) -> Usage | None:
    """Anthropic 응답에서 토큰 수를 읽는다. usage 가 없으면(테스트용 가짜 응답 등) None."""
    usage = getattr(response, "usage", None)
    if usage is None:
        return None
    return Usage(
        model=getattr(response, "model", None) or model,
        input_tokens=int(getattr(usage, "input_tokens", 0) or 0),
        output_tokens=int(getattr(usage, "output_tokens", 0) or 0),
    )


def error_name(err: BaseException) -> str:
    """
    오류의 종류 이름 (예: "httpx.ConnectError", "openai.APIConnectionError"). 질문 기록에 남기는 용도다.
    패키지 이름을 앞에 붙인다: OpenAI 와 Anthropic 은 같은 이름의 오류(APIConnectionError)를 쓴다.
    오류 메시지는 넣지 않는다 (모델 출력이나 질문 글의 조각이 섞여 있을 수 있다).
    """
    kind = type(err)
    return f"{kind.__module__.split('.')[0]}.{kind.__name__}"


class AnswerTrace(BaseModel):
    """
    답변 하나가 만들어진 과정. 질문 기록(ask_logs, app/asklog/recorder.py)에 남기는 용도다.
    학생에게 가는 응답에는 넣지 않는다.
    """

    # 어느 길로 끝났는지: crisis_regex(위기 정규식) | crisis_intent(의도 분석이 위기로 판단) | crisis_generator(답변 모델이 위기로 판단)
    #   emotional(감정 안내) | listen_button("조금 더 이야기할래요" 버튼) | fixed(인사·소개·잡담·되묻기) | mentor(멘토 요청)
    #   search(검색해서 답함. 근거 부족 포함) | error(일시 오류) | demo(RAG 꺼짐)
    route: str = "search"
    # 고정 문구로 답했으면 그 종류 (예: safety, T1, intro, about:privacy, no_evidence). 모델이 쓴 답변이면 None
    fixed_reply: str | None = None
    emotional_state: str | None = None  # 감정 단계 (T0~T5, none). 분석하지 않았으면 None
    is_follow_up: bool = False  # 앞 질문에 이어지는 질문이었는지
    standalone_question: str | None = None  # 이어지는 질문을 혼자서도 뜻이 통하게 고쳐 쓴 것
    # 검색 결과: {hits, top_score, posts: [{source_id, score, tagged, nicknames}], tag_search, career_paths, career_fields, excluded_seen}
    retrieval: dict | None = None
    # 일시 오류로 끝났을 때만: 어느 단계에서(build·retrieve·context·generate), 어떤 종류의 오류였는지 (예: "httpx.ConnectError").
    # 오류 종류 이름만 적는다. 오류 메시지·질문 글은 넣지 않는다. 질문 기록에는 retrieval 칸 안에 함께 저장한다 (asklog/recorder.py)
    error_stage: str | None = None
    error_type: str | None = None
    used_chunk_ids: list[str] = Field(default_factory=list)  # 답변이 실제로 근거로 삼은 조각
    # 카드마다: 본문과 그 카드가 인용한 원문 사이의 가장 긴 연속 일치 글자 수 (cards.card_copy_lengths). 기록만 한다
    copy_lengths: list[int] = Field(default_factory=list)
    # 의도를 규칙이 정했으면 그 판정 주체 (예: "rule:bye"). 질문 기록의 intent_model 칸에 모델 이름 대신 적는다
    intent_stage: str | None = None
    timings: dict[str, int] = Field(default_factory=dict)  # 단계별 걸린 시간(ms): intent, retrieve, context, generate, total
    usage: dict[str, Usage] = Field(default_factory=dict)  # 'intent'(의도 분석), 'answer'(답변 생성)
    settings: dict = Field(default_factory=dict)  # 그때의 주요 설정값 (top_k, max_posts, 유사도 하한 등)


class Chunk(BaseModel):
    """
    검색 단위 하나. 필드 이름은 match_chunks 함수의 결과 칸 이름과 같다.
    (chunks 테이블 + 글(sources)의 title·url·published_at + 인물(people)의 nickname 을 합친 모양)
    """

    chunk_id: str = Field(..., description='chunks.id = "{글번호}-{순서 두 자리}" (예: 134676010-03)')
    source_id: str = Field(..., description="글번호 (sources.id)")
    person_id: str = ""
    chunk_index: int = Field(..., description="글 안에서 몇 번째 조각인지 (1부터. 앞뒤 chunk 를 찾을 때 쓴다)")
    question: str = Field("", description="인터뷰 질문. 에세이 조각은 빈 값")
    content: str = Field(..., description="본문 조각")
    visibility: Visibility
    topics: list[str] = Field(default_factory=list)
    career_paths: list[str] = Field(default_factory=list, description="TAGS.md 의 영어 code")
    career_fields: list[str] = Field(default_factory=list, description="TAGS.md 의 영어 code")
    title: str = Field("", description="글 제목 (sources.title). 졸업생 이름이 들어 있을 수 있다")
    url: str | None = Field(None, description="원문 주소 (sources.url)")
    published_at: str | None = Field(None, description="글 게시일 (sources.published_at, 예: 2023-05-10)")
    nickname: str = Field("", description="별명 (people.nickname). L3 가 아니면 학생에게 보여주지 않는다")
    # 선배 카드에 그대로 보이는 말. 데이터에 정해 둔 값 (supabase/migrations/0011). 없으면 답변 모델이 쓴 값을 쓴다
    path_label: str | None = Field(None, description="택한 길 (people.path_label, 예: 검정고시로 대학에 간 길)")
    status_at_interview: str | None = Field(None, description="인터뷰 당시 근황 (interview_status, 이 글에서 이 사람)")
    embedding: list[float] | None = Field(None, description="임베딩 벡터. 로컬 검색(InMemoryVectorStore)에서만 쓴다")

    @property
    def display_name(self) -> str:
        """
        학생에게(그리고 Claude 에게) 보여줄 이름. L3 만 별명을 쓰고, 나머지는 '졸업생 (익명)'.
        진로 태그는 영어 code 라 그대로 보여주면 안 되고(TAGS.md 규칙), 경로 요약(path_summary)은
        기관 이름이 들어 있어 익명 글에서 누구인지 드러날 수 있어서 넣지 않는다.
        """
        if self.visibility == "L3" and self.nickname:
            return self.nickname
        return "졸업생 (익명)"


class ScoredChunk(BaseModel):
    chunk: Chunk
    score: float = Field(..., description="질문과의 유사도 (코사인, 클수록 비슷함)")


class CardPiece(BaseModel):
    """카드 본문의 조각 하나. 근거 chunk 가 없으면 pipeline 이 버린다."""

    text: str
    chunk_ids: list[str] = Field(default_factory=list)


class GeneratedCard(BaseModel):
    """Claude 가 쓴 선배 한 명의 카드."""

    label: str = Field(..., description="그 선배가 택한 길 = 어떻게 갔나 (예: '작게 바로 시작한 길')")
    one_liner: str | None = Field(None, description="인터뷰 당시의 상태, 명사형 15자 이내 (예: '대학생 · 프로젝트 활동'). 모르면 None")
    body: list[CardPiece] = Field(default_factory=list)


class GeneratorOutput(BaseModel):
    """Claude 구조화 출력. generator.OUTPUT_SCHEMA 와 모양이 같아야 한다."""

    answer_type: AnswerType
    headline: str = ""
    compare: str | None = None
    cards: list[GeneratedCard] = Field(default_factory=list)
    # 정리형 답변(방법·팁 질문)의 문단. 이때는 cards 가 비어 있다
    summary: list[CardPiece] = Field(default_factory=list)
    # 글이 학생이 물은 주제를 직접 다루는지. indirect 면 '직접 다룬 이야기는 적다'고 밝히고 멘토도 함께 권한다 (유형 F)
    topic_match: Literal["direct", "indirect"] = "direct"
    closing: str | None = None
    # 이 답을 만드는 데 쓴 토큰 수 (Claude 가 쓴 값이 아니라 호출 뒤에 붙인다). 질문 기록용
    usage: Usage | None = Field(None, exclude=True)


class RagSource(BaseModel):
    """답변에 실제로 쓴 출처 하나. 공개 등급 규칙은 pipeline.to_source 가 적용한다."""

    chunk_id: str
    source_id: str
    alumni: str = Field(..., description="화면에 보여줄 이름 (Chunk.display_name)")
    title: str = ""
    excerpt: str | None = Field(None, description="L1 이면 None")
    visibility: Literal["L1", "L2", "L3"]
    published_at: str | None = None
    url: str | None = Field(None, description="L3 일 때만")
    senior_label: str = Field("", description="이 글의 선배를 부르는 라벨 ('선배 A'). 본문의 라벨과 같다")


class RagCard(BaseModel):
    """근거 검증을 통과한 카드 한 장 (선배 한 명)."""

    nickname: str | None = Field(None, description="공개 등급 L3 인 선배의 별명. 그 외에는 None (화면에는 label 만)")
    senior_label: str = Field("", description="'선배 A' 같은 라벨. 별명 대신 화면에 보여 준다 (답변마다 A 부터 새로 붙인다)")
    label: str
    one_liner: str | None = None  # status_short 와 같은 값 (예전 화면용)
    status_short: str | None = Field(None, description="인터뷰 당시의 상태. 명사형 15자 이내, 회사·학교 이름 없음")
    interview_year: int | None = Field(None, description="그 글이 쓰인 해. 화면의 'OOOO년 인터뷰' 배지")
    body: list[str]
    sources: list[RagSource] = Field(..., description="이 카드의 조각들이 실제로 인용한 chunk (카드별 출처)")
    avatar_id: str = Field(..., description="'avatar-1'~'avatar-7'. 같은 선배는 어느 답변에서든 같은 값")


class RagStructured(BaseModel):
    """카드형 답변. app/rag/adapter.py 가 /ask 응답의 structured 로 바꾼다."""

    headline: str
    # 머리말 위의 작은 회색 한 줄 ("선배 이야기 2개를 찾았어요"). 코드가 만든다 (cards.result_line_for). 카드가 있을 때만
    result_line: str | None = None
    # 머리말 바로 아래의 작은 제목. 글이 물은 주제를 직접 다루지 않을 때 "대신 ~ 이야기가 있어요."가 들어간다
    sub_headline: str | None = None
    compare: str | None = None
    cards: list[RagCard]
    # 정리형 답변: 선배별로 나누지 않고 문단 글로 쓴 것. 이때 cards 는 비어 있고, 출처는 summary_sources 에 모은다
    summary: list[str] = Field(default_factory=list)
    summary_sources: list[RagSource] = Field(default_factory=list)
    closing: str | None = None


class RagAnswer(BaseModel):
    answer_type: AnswerType
    answer: str = Field(..., description="문단형 글. 카드형 답변이면 카드를 글로 풀어 쓴 것 (카드를 못 그리는 화면용)")
    sources: list[RagSource] = Field(default_factory=list)
    structured: RagStructured | None = Field(None, description="카드형 답변. answer_type 이 answer 일 때만")
    # 1차 의도 분석 결과 (app/rag/intent.py). 분석을 안 했거나 실패했으면 None
    intent: str | None = None
    user_context: str | None = None
    title: str | None = None  # 대화 목록에 보일 제목 (의도 분석이 정한 것, clean_title 을 거침). 없으면 None
    # 꾸로록 자신에 대한 질문(about_service)에 고정 문구로 답했을 때: 어느 측면인지, 다음에 물어볼 예시
    about_aspect: str | None = None
    follow_ups: list[str] = Field(default_factory=list)
    emphasis: str | None = None  # 고정 문구 안에서 굵게 강조할 문장
    # 답의 모양: paragraph(문단형) | cards(카드형) | mixed(문단 + 카드). 선배 이야기로 답했을 때만
    answer_format: str | None = None
    question_type: str | None = None  # 질문 유형 (how_to | choice | experience | mixed | compare)
    topic_indirect: bool = False  # 글이 물은 주제를 직접 다루지 않아, 가까운 이야기로 답했는지 (유형 F)
    # 멘토·프로필을 찾는 말(mentor_request)일 때: 멘토 추천에 넘길 말. 있으면 화면이 멘토 카드를 그린다
    mentor_query: str | None = None
    # 검색·Claude 호출이 실패해서 no_evidence 로 대신 답했는지. API 응답에는 나가지 않는다.
    # (성능 측정 때 '진짜 근거 부족'과 '오류'를 구분하려고 둔다)
    failed: bool = False
    # 이어지는 질문("다른 선배 얘기도", "더 자세히")에 더 전할 이야기가 없어서 no_evidence 로 답했는지
    no_more: bool = False
    safety_notice: bool = False  # 위기 안내였는지 (예전에는 상담 번호가 든 안내. 지금은 번호를 넣지 않는다)
    crisis_notice: bool = False  # 위기 안내(T0)였는지
    more_hint: bool = False  # 맺음말에 "다른 선배 이야기도 더 있어요"를 붙였는지 (대화당 한 번만 붙이려고 표시한다)
    preface: str | None = None  # 카드 답변 위에 붙이는 한 줄 (감정이 담긴 진로 고민일 때)
    # 처리 과정 (검색 결과·시간·토큰). 질문 기록에만 쓰고 API 응답에는 나가지 않는다
    trace: AnswerTrace | None = Field(None, exclude=True)
