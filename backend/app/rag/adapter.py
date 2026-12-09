"""
RagAnswer(RAG 내부 형식) → AskResponse(/ask 응답 형식) 변환.

응답 형식은 docs/proposals/ask-plan.md 의 제안대로 새 선택 필드를 쓴다.
  - answer_type: 그대로 넘긴다 (answer | no_evidence | off_topic | safety)
  - has_enough_evidence: no_evidence 일 때만 False (지금 프론트와의 하위 호환)
  - 출처: answer 일 때만 넣는다. L1 출처도 빼지 않고 excerpt=None 으로 넣는다
          (공개 등급 규칙은 schemas.Source 가 한 번 더 강제한다: L1 은 excerpt 없음, url·title 은 L3 만)
  - 같은 글의 chunk 여러 개: 프론트가 interview_id 를 key 로 쓰므로 글 하나당 출처 하나로 합친다
  - structured: 카드형 답변. 카드마다 그 카드가 인용한 글만 sources 로 붙는다
"""

from app.rag.models import RagAnswer, RagSource, RagStructured
from app.schemas import AnswerCard, AskResponse, Source, StructuredAnswer

EXCERPT_SEPARATOR = "\n…\n"


def _merge_source(source_id: str, group: list[RagSource]) -> Source:
    """같은 글에서 나온 출처들을 하나로 합친다."""
    first = group[0]
    excerpts = [s.excerpt for s in group if s.excerpt]
    return Source(
        alumni=first.senior_label or first.alumni,  # 별명 대신 '선배 A' 라벨
        senior_label=first.senior_label or None,
        excerpt=EXCERPT_SEPARATOR.join(excerpts) or None,
        interview_id=source_id,
        visibility=first.visibility,
        date=first.published_at,
        url=first.url,
        title=first.title,  # L3 가 아니면 pipeline.public_title 이 이미 비웠고, Source 가 한 번 더 막는다
    )


def _merge_sources(sources: list[RagSource]) -> list[Source]:
    """chunk 단위 출처를 글 단위로 묶는다 (처음 나온 순서 유지)."""
    by_source: dict[str, list[RagSource]] = {}
    for s in sources:
        by_source.setdefault(s.source_id, []).append(s)
    return [_merge_source(sid, group) for sid, group in by_source.items()]


def _to_structured(structured: RagStructured) -> StructuredAnswer:
    return StructuredAnswer(
        result_line=structured.result_line,
        headline=structured.headline,
        sub_headline=structured.sub_headline,
        compare=structured.compare,
        cards=[
            AnswerCard(
                id=f"card-{n}",
                nickname=card.nickname,
                senior_label=card.senior_label or None,
                label=card.label,
                one_liner=card.one_liner,
                status_short=card.status_short,
                interview_year=card.interview_year,
                body=card.body,
                sources=_merge_sources(card.sources),
                avatar_id=card.avatar_id,
            )
            for n, card in enumerate(structured.cards, start=1)
        ],
        summary=structured.summary,
        closing=structured.closing,
    )


def to_ask_response(result: RagAnswer) -> AskResponse:
    is_answer = result.answer_type == "answer"
    return AskResponse(
        answer=result.answer,
        structured=_to_structured(result.structured) if is_answer and result.structured else None,
        # 출처는 답변일 때, 그리고 멘토 요청에서 학생이 가리킨 선배의 글(원문 링크)이 있을 때만 넣는다
        sources=_merge_sources(result.sources) if is_answer or result.mentor_query is not None else [],
        has_enough_evidence=result.answer_type != "no_evidence",
        answer_type=result.answer_type,
        no_more=result.no_more,
        safety_notice=result.safety_notice,
        crisis_notice=result.crisis_notice,
        more_hint=result.more_hint,
        preface=result.preface,
        temporary_error=result.failed,  # 검색·AI 호출이 실패해 임시 안내로 대신 답한 경우
        intent=result.intent,
        user_context=result.user_context,
        title=result.title,
        about_aspect=result.about_aspect,
        follow_ups=result.follow_ups,
        emphasis=result.emphasis,
        answer_format=result.answer_format,
        question_type=result.question_type,
        topic_indirect=result.topic_indirect,
        # 근거 부족 답("여기까지예요")은 원래 멘토 카드를 그린다. mentor_query 는 그 멘토를 고를 말로만 쓴다 (show_mentors 는 그대로 false)
        show_mentors=result.mentor_query is not None and result.answer_type != "no_evidence",
        mentor_query=result.mentor_query,
        used_chunk_ids=list(dict.fromkeys(s.chunk_id for s in result.sources)) if is_answer else [],
    )
