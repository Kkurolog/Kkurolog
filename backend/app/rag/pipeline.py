"""
RAG 본체: 질문 하나 → RagAnswer.

  1. 위기 단어가 있으면 바로 위기 안내 (검색·API 호출 없음)
  1-1. 의도 분석 (app/rag/intent.py): 인사·서비스 소개·잡담·막연한 고민이면 고정 문구로 끝낸다.
       진로 질문이거나 분석에 실패하면 아래로 계속 간다
  2. 질문 임베딩 → Top-K 검색 → 유사도 하한 미만 버림
     의도 분석이 경로·분야 태그를 뽑았으면(예: 창업), 그 태그가 있는 선배의 chunk 를 한 번 더 찾아 합친다
  3. 남은 chunk 의 앞뒤 chunk 를 붙이고, 같은 글끼리 묶어 최대 max_posts 개 글로 정리
     (태그가 맞는 선배의 글에 자리를 먼저 준다 → pick_posts)
     시간·정리 조건(의도 분석의 year_from·year_to·recent·overview)이 있으면: 그 연도의 글 안에서만 찾고,
     최신순이면 관련 있는 글 가운데 날짜가 늦은 글부터, 정리해 달라면 글을 더 많이(overview_max_posts) 고른다
  4. Claude 구조화 출력 → answer_type + 선배별 카드 (조각마다 근거 chunk id)
  5. 카드 조립 (app/rag/cards.py): 근거 없는 조각·카드는 버리고, 카드마다 그 카드의 출처를 붙인다
     남은 카드가 없으면 '근거 부족'으로 바꾼다 (출처 없는 답변은 내보내지 않는다)

오류 처리: 임베딩·검색·Claude 호출 중 어디서든 실패하면(429, 네트워크, 시간 초과, 이상한 응답 등)
  500 오류 대신 no_evidence + 안내 문구(TEMPORARY_ERROR_MESSAGE)로 답하고 failed=True 로 표시한다.
  → 프론트는 고칠 필요 없이 '멘토 찾아보기'로 이어진다. 원인은 서버 로그에 남긴다.

기록: answer() 는 결과에 처리 과정(RagAnswer.trace: 어느 길로 끝났는지, 검색 결과, 단계별 시간, 토큰 수)을 붙인다.
  학생에게 가는 응답에는 나가지 않고, 질문 기록(ask_logs, app/asklog/)과 성능 측정에만 쓴다.
"""

import logging
import re
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field

from app.rag.cards import (
    MAX_MIXED_SUMMARY_PARAGRAPHS,
    apply_interview_tense,
    apply_senior_labels,
    assemble_cards,
    assemble_summary,
    card_copy_lengths,
    compose_text,
    lift_sub_headline,
    result_line_for,
    valid_summary,
)
from app.rag.conditions import (
    FIELD_DETAIL_TERMS,
    field_details_in,
    join_mentor_query,
    normalize_for_search,
    only_non_it_dev,
    parse_conditions,
)
from app.rag.about_facts import ASPECT_FACTS
from app.rag.about_writer import AboutWriter
from app.rag.config import RagSettings
from app.rag.embedding import Embedder
from app.rag.generator import ContextDoc, Generator, senior_labels
from app.rag.intent import (
    BUTTON_QUESTIONS,
    LISTEN_BUTTONS,
    LISTEN_MESSAGE,
    FixedReply,
    IntentAnalyzer,
    IntentResult,
    about_message_from,
    add_put_aside,
    apply_conditions,
    emotional_reply_for,
    excluded_tags,
    exclusion_words,
    MENTOR_MESSAGE,
    MENTOR_POINTED_MESSAGE,
    fixed_reply_for,
    mentor_query,
    mentor_query_extra,
    mentor_words,
    has_emotion_word,
    preface_for,
)
from app.rag.messages import (
    CRISIS_FOLLOWUP_MESSAGE,
    MORE_STORIES_HINT,
    NO_MORE_MESSAGE,
    NO_EVIDENCE_MESSAGE,
    NO_TIME_MATCH_MESSAGE,
    OFF_TOPIC_MESSAGE,
    safety_message,
    TEMPORARY_ERROR_MESSAGE,
    is_crisis_followup,
    looks_like_crisis,  # 위기 신호 판정은 app/services/answer.py 의 함수 하나만 쓴다
)
from app.rag.models import AnswerTrace, Chunk, RagAnswer, RagSource, ScoredChunk, error_name
from app.rag.pointing import Pointed, label_map, labels_for_posts, pointed_seniors
from app.rag.store import PUBLIC_VISIBILITY, VectorStore

logger = logging.getLogger("uvicorn.error")


# 글 제목 끝에 붙은 글쓴이 표기: "제목 - 실명 [별명]", "제목 - 별명 실명"
_AUTHOR_TAIL = re.compile(r"\s+-\s+(?P<tail>[^-]{1,30})$")


def strip_author(title: str, nickname: str) -> str:
    """
    제목 끝의 글쓴이 표기를 지운다. 예: "나의 길 찾기 - 홍길동 [새벽]" → "나의 길 찾기"
    실명은 어떤 응답에도 넣지 않는 것이 규칙인데, gschool.kr 글 39개 중 20개는 제목 끝에 실명이 붙어 있다.
    실명은 backend 가 알지 못하므로(검색 함수가 내보내지 않는다), '끝 부분에 그 글의 별명이 들어 있으면
    그 끝 부분 전체를 글쓴이 표기로 보고' 지운다. "…하는 [새벽] 이야기"처럼 별명만 있는 제목은 그대로 둔다.
    ⚠️ 새 글을 넣으면 실명이 남는 제목이 없는지 다시 확인한다 (제목 모양이 다르면 이 규칙이 못 잡는다).
    """
    match = _AUTHOR_TAIL.search(title)
    if match and nickname and nickname in match["tail"]:
        return title[: match.start()].rstrip()
    return title


_BRACKETED = re.compile(r"\s*\[[^\]]{1,20}\]\s*")


def strip_nickname(title: str, nickname: str) -> str:
    """
    제목 속 별명을 지운다. 예: "공동체 삶을 고민하는 [공주] 이야기" → "공동체 삶을 고민하는 이야기"
    gschool.kr 글 39개 중 10개는 글쓴이 표기를 지운 뒤에도 제목 가운데에 별명이 남아 있었다 (9개는 [별명], 1개는 "루뎅이야기").
    별명은 원문 사이트에서 이름을 찾는 열쇠가 된다 (3단계, 2026-11-30).
      - [ ] 로 싼 말은 별명이든 아니든 모두 지운다 (별명이 바뀌어도 걸리게)
      - 괄호 없이 붙은 그 글의 별명도 지운다
      - 지운 뒤 끝이 '이야기'가 아니면 '이야기'를 붙인다 ("…전달하는 [허브]" → "…전달하는 이야기")
    """
    cleaned = _BRACKETED.sub(" ", title)
    if nickname:
        cleaned = cleaned.replace(nickname, " ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if cleaned != title.strip() and not cleaned.endswith("이야기"):
        cleaned = f"{cleaned} 이야기"
    return cleaned


def public_title(chunk: Chunk) -> str:
    """
    글 제목. L3 만 쓰고(글쓴이 표기와 별명은 지운다) L1·L2 는 빈 문자열.
    인터뷰 제목에 졸업생 이름이 들어 있는 경우가 많아, 익명 글의 제목을 쓰면 누구인지 드러난다.
    (Claude 에게 넘기는 근거와 출처 모두에 적용)
    """
    if chunk.visibility != "L3":
        return ""
    return strip_nickname(strip_author(chunk.title, chunk.nickname), chunk.nickname)


def to_source(chunk: Chunk) -> RagSource:
    """공개 등급에 맞춰 출처를 만든다. L1 은 원문 비공개, 글 주소와 제목은 L3 만."""
    return RagSource(
        chunk_id=chunk.chunk_id,
        source_id=chunk.source_id,
        alumni=chunk.display_name,
        title=public_title(chunk),
        excerpt=None if chunk.visibility == "L1" else chunk.content,
        visibility=chunk.visibility,
        published_at=chunk.published_at,
        url=chunk.url if chunk.visibility == "L3" else None,
    )

MAX_MENTOR_TARGETS = 4  # 멘토 요청에서 참고할 앞 답변의 글 수 (카드 최대 4장)
EXCLUDE_SEARCH_FACTOR = 4  # 이미 본 글을 뺄 때는 이만큼 더 넉넉히 찾는다
DETAIL_SCAN = 8  # '의대' 같은 분야 상세 값으로 찾은 선배의 글에서 앞쪽 몇 조각을 살펴볼지
DETAIL_CHUNKS = 2  # 그중 그 말이 나오는 조각을 몇 개까지 쓸지
# 학생이 앞 답변의 선배를 가리켜 다시 물었을 때 (app/rag/pointing.py): 그 선배의 글만 넘긴다
PIN_SEARCH_K = 50  # 가리킨 글의 조각을 찾으려고 넓게 찾는 개수 (match_chunks 의 상한)
PIN_CHUNKS_PER_POST = 3  # 가리킨 글 하나에서 질문과 가까운 조각을 이만큼 (앞뒤 조각은 build_context 가 붙인다)
PIN_FALLBACK_CHUNKS = 6  # 질문과 가까운 조각이 하나도 안 걸렸으면 글의 앞에서부터 이만큼 넘긴다 (글의 중앙값이 6조각)
TIME_CHUNKS_PER_POST = 2  # 시간 조건으로 넓게 찾을 때 글 하나에서 남길 조각 수 (넘기는 글이 너무 길어지지 않게)

# 질문 기록에 함께 남기는 설정값 (나중에 "이 답은 어떤 설정에서 나왔나"를 알 수 있게)
TRACED_SETTINGS = (
    "top_k", "max_posts", "similarity_floor", "neighbor_window", "tag_reserved_posts", "tag_top_k",
    "tag_similarity_floor", "exclude_penalty", "embedding_model", "claude_model", "claude_effort", "intent_model",
)


@dataclass
class Retrieval:
    """검색 결과."""

    hits: list[ScoredChunk] = field(default_factory=list)  # 유사도 높은 순, chunk 중복 없음
    # 질문이 찾는 경로·분야 태그가 있는 선배의 글 (태그 검색을 하지 않았으면 비어 있다)
    tagged_sources: set[str] = field(default_factory=set)
    by_date: bool = False  # true 면 글을 점수가 아니라 날짜가 늦은 순으로 고른다 (최신순)
    max_posts: int | None = None  # 답변 모델에 넘길 글 수 (None 이면 설정의 max_posts). 정리해 달라는 질문은 더 많이
    # 학생이 가리킨 앞 답변의 선배 글 (가리킨 순서). 있으면 글을 점수로 고르지 않고 이 글들만 이 순서로 넘긴다
    pinned_sources: list[str] = field(default_factory=list)


def post_year(chunk: Chunk) -> int | None:
    """글이 나온 연도 (sources.published_at 의 앞 네 자리). 모르면 None."""
    match = re.match(r"(\d{4})", chunk.published_at or "")
    return int(match.group(1)) if match else None


def in_years(chunk: Chunk, year_from: int | None, year_to: int | None) -> bool:
    """글 연도가 범위 안인지. 범위가 없으면 늘 true, 연도를 모르는 글은 범위가 있으면 뺀다."""
    if year_from is None and year_to is None:
        return True
    year = post_year(chunk)
    if year is None:
        return False
    return (year_from is None or year >= year_from) and (year_to is None or year <= year_to)


def cap_per_post(hits: list[ScoredChunk], limit: int) -> list[ScoredChunk]:
    """점수 높은 순으로, 글 하나에서 limit 개까지만 남긴다."""
    count: dict[str, int] = {}
    kept = []
    for h in sorted(hits, key=lambda h: h.score, reverse=True):
        sid = h.chunk.source_id
        if count.get(sid, 0) < limit:
            count[sid] = count.get(sid, 0) + 1
            kept.append(h)
    return kept


@contextmanager
def timed(trace: AnswerTrace, step: str):
    """이 안에서 걸린 시간(ms)을 trace.timings[step] 에 더한다."""
    started = time.perf_counter()
    try:
        yield
    finally:
        trace.timings[step] = trace.timings.get(step, 0) + round((time.perf_counter() - started) * 1000)


def retrieval_record(found: Retrieval, docs: list[ContextDoc], intent: IntentResult | None, excluded_seen: bool) -> dict:
    """검색 결과를 질문 기록용으로 줄인다: 답변 모델에게 전달된 글 번호·점수·별명만 (원문·실명은 넣지 않는다)."""
    best: dict[str, float] = {}
    nicknames: dict[str, list[str]] = {}
    for h in found.hits:
        sid = h.chunk.source_id
        best[sid] = max(best.get(sid, 0.0), h.score)
        if h.chunk.nickname and h.chunk.nickname not in nicknames.setdefault(sid, []):
            nicknames[sid].append(h.chunk.nickname)
    return {
        "hits": len(found.hits),
        "top_score": round(found.hits[0].score, 3) if found.hits else None,
        "posts": [
            {
                "source_id": d.source_id,
                "score": round(best.get(d.source_id, 0.0), 3),
                "tagged": d.source_id in found.tagged_sources,
                "nicknames": nicknames.get(d.source_id, []),
            }
            for d in docs
        ],
        "tag_search": bool(found.tagged_sources),
        "career_paths": list(intent.career_paths) if intent else [],
        "career_fields": list(intent.career_fields) if intent else [],
        "excluded_seen": excluded_seen,
        "pinned": bool(found.pinned_sources),  # 학생이 앞 답변의 선배를 가리켜서 그 글로 답했는지
        # 답변 모델에 넘긴 조각 가운데 이 대화에서 이미 보여 준 것의 수 (되풀이하지 말라고 표시한 조각)
        "shown_chunks": sum(len(d.shown_chunk_ids) for d in docs),
        # 시간·정리 조건 (없으면 null·false)
        "years": [intent.year_from, intent.year_to] if intent and (intent.year_from or intent.year_to) else None,
        "recent": bool(intent and intent.recent),
        "overview": bool(intent and intent.overview),
        "topic_free": bool(intent and intent.topic_free),
    }


# ---- 진행 단계 알림 (/ask/stream) ----
def searching_event(intent: IntentResult | None) -> dict:
    """검색을 시작할 때 화면에 보내는 알림. 화면은 format 으로 답이 올 자리의 뼈대 모양을 정한다.
    topic(질문 주제, 예: "대학 대신 취업한 이유")은 감정이 섞이지 않은 질문일 때만 보낸다
    (감정이 담긴 고민의 주제를 화면에 다시 비추지 않는다)."""
    plain = intent is not None and intent.emotional_state == "none"
    return {
        "stage": "searching",
        "format": intent.answer_format if intent is not None else None,
        "topic": intent.title if plain else None,  # 의도 분석이 이미 clean_title 을 거쳤다
    }


def writing_event(docs: list[ContextDoc]) -> dict:
    """답변 모델을 부르기 직전에 보내는 알림: 넘긴 글 수와 그 글을 쓴 선배 수 (화면이 뼈대 카드 수를 맞춘다)."""
    people = {(d.chunks[0].person_id if d.chunks and d.chunks[0].person_id else d.source_id) for d in docs}
    return {"stage": "writing", "posts": len(docs), "seniors": len(people)}


def report(progress: Callable[[dict], None] | None, event: dict) -> None:
    """진행 단계 알림을 보낸다. 알림이 실패해도 답변은 계속 만든다."""
    if progress is None:
        return
    try:
        progress(event)
    except Exception as err:
        logger.warning("진행 단계 알림 실패 (답변은 계속): %s", type(err).__name__)


def pick_posts(
    hits: list[ScoredChunk],
    max_posts: int,
    tagged_sources: set[str] | frozenset = frozenset(),
    reserved: int = 0,
    by_date: bool = False,
) -> list[str]:
    """
    Claude 에게 넘길 글을 고른다 (글번호 목록, 앞에 있을수록 먼저 보여 준다).
    글의 점수 = 그 글에서 가장 점수 높은 chunk. 태그가 맞는 선배의 글에 reserved 개 자리를 먼저 주고,
    남은 자리는 태그와 상관없이 점수 순으로 채운다.
    by_date: 점수 대신 글 날짜가 늦은 순으로 줄 세운다 (같은 날이면 점수 순). 태그 자리를 먼저 주는 것은 같다.

    한 사람에게는 자리를 하나만 먼저 준다. 글이 여러 편인 선배(홈페이지 글 + 직접 인터뷰 등)의 글 두 편이 함께 뽑히면
    화면에는 '선배 A'와 '선배 B'로 따로 나와 한 사람이 두 사람처럼 보이고, 태그 자리 두 개를 한 사람이 다 가져간다.
    그래서 사람마다 순위가 가장 높은 글 하나씩을 먼저 줄 세우고, 같은 사람의 다른 글은 그 뒤로 보낸다.
    (빼지는 않는다. 다른 선배의 글이 모자라면 같은 사람의 글로 자리를 채운다 → 넘기는 글 수는 줄지 않는다)
    """
    best: dict[str, float] = {}
    dates: dict[str, str] = {}
    person: dict[str, str] = {}  # 글번호 → 그 글에서 가장 점수 높은 chunk 의 사람 (person_id 가 없으면 글번호)
    for h in hits:
        sid = h.chunk.source_id
        if sid not in best or h.score > best[sid]:
            best[sid] = h.score
            person[sid] = h.chunk.person_id or sid
        dates.setdefault(sid, h.chunk.published_at or "")
    ranked = sorted(best, key=best.get, reverse=True)
    if by_date:
        ranked = sorted(ranked, key=lambda s: dates[s], reverse=True)  # 안정 정렬: 같은 날짜는 점수 순 그대로
    seen: set[str] = set()
    lead, repeat = [], []  # lead: 사람마다 순위가 가장 높은 글, repeat: 같은 사람의 다른 글
    for s in ranked:
        (repeat if person[s] in seen else lead).append(s)
        seen.add(person[s])
    first = [s for s in lead if s in tagged_sources][:reserved]
    rest = [s for s in lead if s not in first]
    return (first + rest + repeat)[:max_posts]


class RagPipeline:
    def __init__(
        self,
        embedder: Embedder,
        store: VectorStore,
        generator: Generator,
        settings: RagSettings,
        intent_analyzer: IntentAnalyzer | None = None,  # None 이면 의도 분석 없이 바로 검색으로 간다
        about_writer: AboutWriter | None = None,  # None 이면 꾸로록 설명은 고정 문구 (기본)
    ) -> None:
        self.embedder = embedder
        self.store = store
        self.generator = generator
        self.settings = settings
        self.intent_analyzer = intent_analyzer
        self.about_writer = about_writer

    # ---- 꾸로록 설명 생성 답 (D안, app/rag/about_writer.py) ----
    def write_about(
        self, fixed: FixedReply, question: str, previous_answer: str | None, trace: AnswerTrace
    ) -> FixedReply:
        """사실표 안에서 고른 답으로 본문만 바꾼다. 예시 질문·안내 줄은 고정 문구와 같다."""
        aspect = fixed.about_aspect
        with timed(trace, "about"):
            result = self.about_writer.write(aspect, question, previous_answer)
        if result.usage is not None:
            trace.usage["about"] = result.usage
        # 질문 기록에는 생성인지 대체 답인지만 남긴다 (답 글·검사 결과는 남기지 않는다)
        trace.fixed_reply = f"about_gen_fallback:{aspect}" if result.fallback else f"about_gen:{aspect}"
        if result.fallback or any(result.dropped.values()):
            logger.info("꾸로록 설명 생성: fallback=%s reason=%s dropped=%s", result.fallback, result.reason, result.dropped)
        emphasis = fixed.emphasis if fixed.emphasis and fixed.emphasis in result.body else None
        return fixed.model_copy(update={"text": about_message_from(aspect, result.body), "emphasis": emphasis})

    # ---- 1. 의도 분석 ----
    def analyze_intent(self, question: str, previous_question: str | None = None) -> IntentResult | None:
        """분석기가 없거나 실패하면 None → 진로 질문처럼 검색으로 보낸다 (분석 때문에 답이 막히지 않게)."""
        if self.intent_analyzer is None:
            return None
        try:
            if previous_question:
                return self.intent_analyzer.analyze(question, previous_question)
            return self.intent_analyzer.analyze(question)
        except Exception:
            logger.exception("의도 분석 실패 → 기존 흐름으로 넘김")
            return None

    # ---- 2. 검색 ----
    def retrieve(
        self,
        question: str,
        intent: IntentResult | None = None,
        exclude_sources: set[str] | None = None,
        pin_sources: list[str] | None = None,
    ) -> Retrieval:
        """
        검색 (아래 _retrieve). 정리해 달라는 질문이면 답변 모델에 넘길 글 수를 overview_max_posts 로 늘린다.
        pin_sources: 학생이 가리킨 앞 답변의 선배 글. 있으면 그 글에서만 찾는다 (retrieve_pinned).
        """
        found = self._retrieve(question, intent, exclude_sources, pin_sources)
        if found.pinned_sources:
            return found
        if intent is not None and intent.overview and found.max_posts is None:
            found.max_posts = self.settings.overview_max_posts
        return found

    def retrieve_pinned(self, vector: list[float], pins: list[str]) -> Retrieval | None:
        """
        학생이 가리킨 선배의 글(pins)에서만 질문과 가까운 조각을 찾는다.
        - 넓게 찾은 결과에서 그 글의 조각만 남긴다. 유사도 하한은 보지 않는다 (학생이 그 선배를 콕 집어 물었다).
        - 그 글의 조각이 하나도 안 걸렸으면 글의 앞부분을 넘긴다 (누구인지·어떤 길을 갔는지가 보통 앞에 있다).
        - 그 글을 읽을 수 없으면(공개가 취소된 글 등) None → 평소 검색으로 돌아간다.
        """
        wanted = set(pins)
        hits = [
            h
            for h in self.store.search(vector, PIN_SEARCH_K)
            if h.chunk.source_id in wanted and h.chunk.visibility in PUBLIC_VISIBILITY
        ]
        hits = cap_per_post(hits, PIN_CHUNKS_PER_POST)
        found_posts = {h.chunk.source_id for h in hits}
        for source_id in pins:
            if source_id in found_posts:
                continue
            head = self.store.get_chunks(source_id, list(range(1, PIN_FALLBACK_CHUNKS + 1)))
            hits += [ScoredChunk(chunk=c, score=0.0) for c in head if c.visibility in PUBLIC_VISIBILITY]
        if not hits:
            return None
        readable = {h.chunk.source_id for h in hits}
        return Retrieval(hits=hits, pinned_sources=[s for s in pins if s in readable])

    def _retrieve(
        self,
        question: str,
        intent: IntentResult | None = None,
        exclude_sources: set[str] | None = None,
        pin_sources: list[str] | None = None,
    ) -> Retrieval:
        """
        질문과 비슷한 chunk 를 찾는다.
        의도 분석이 질문에서 경로·분야 태그를 뽑았으면(intent.career_paths·career_fields),
        그 태그가 있는 선배의 chunk 만 한 번 더 찾아서 합친다 → build_context 가 그 선배들의 글을 먼저 고른다.
        """
        s = self.settings
        # "자기개발" → "자기계발": 맞춤법 실수 때문에 IT 개발 글이 걸리지 않게 (app/rag/conditions.py)
        vector = self.embedder.embed([normalize_for_search(question)])[0]
        if pin_sources:  # "선배 C는 대학에 갔어?" → 앞 답변의 선배 C 글에서만 찾는다
            pinned = self.retrieve_pinned(vector, pin_sources)
            if pinned is not None:
                return pinned
        # exclude_sources: 이미 보여 준 글 ("다른 선배 얘기도 들려줘"). 그 글을 빼도 남는 게 있게 더 넉넉히 찾는다
        exclude = exclude_sources or set()
        # 학생이 뺀 길·분야 ("대학 못 간", "취업 안 하고"). 의도 분석이 없으면 규칙으로만 찾는다
        unwanted = excluded_tags(intent) if intent else parse_conditions(question).excluded
        # 깎을 대상만 정한다 (답변 모델에 '뺀 조건'으로 알리지는 않는다): '개발'이 동음이의어뿐이면 IT 선배를 뒤로
        penalized = unwanted | ({"dev_it"} if only_non_it_dev(question) else set())
        if intent is not None and intent.has_time_condition:  # "2023년 인터뷰", "최근 선배들"
            return self.retrieve_in_time(vector, question, intent, exclude, unwanted, penalized)
        # 정리해 달라는 질문은 글을 더 많이 고르므로 후보도 두 배로 찾는다
        overview = bool(intent and intent.overview)
        # 뺀 길의 조각이 뒤로 가도 남는 게 있게, 뺀 것이 있으면 더 넉넉히 찾는다 ("대학 말고 다른 길"은 대학 글이 많이 걸린다)
        widen = EXCLUDE_SEARCH_FACTOR if exclude or penalized else 2 if overview else 1
        hits = [
            self.penalize(h, penalized)
            for h in self.store.search(vector, s.top_k * widen)
            if h.score >= s.similarity_floor
            and h.chunk.visibility in PUBLIC_VISIBILITY
            and h.chunk.source_id not in exclude
        ]
        hits.sort(key=lambda h: h.score, reverse=True)
        # 넓게 찾은 건 '깎은 뒤에도 남을 후보'를 얻으려는 것뿐이다. 답변 모델에 넘기는 양은 그대로 두려고,
        # 다시 줄 세운 뒤 원래 개수(top_k)만 남긴다. (이미 본 글을 빼는 경우는 예전처럼 넉넉히 둔다)
        trim = bool(penalized) and not exclude
        if trim:
            hits = hits[: s.top_k * (2 if overview else 1)]
        paths = intent.career_paths if intent else []
        fields = intent.career_fields if intent else []
        # 정식 태그가 없는 분야("의대" → field_detail "의학")를 가진 선배의 글. 태그가 맞는 선배처럼 자리를 먼저 준다
        detail = self.detail_hits(question, hits[0].score if hits else s.similarity_floor, exclude, unwanted)
        if s.tag_reserved_posts <= 0 or not (paths or fields or detail):
            return Retrieval(hits=hits)
        if not (paths or fields):
            merged = {h.chunk.chunk_id: h for h in [*detail, *hits]}
            return Retrieval(
                hits=sorted(merged.values(), key=lambda h: h.score, reverse=True),
                tagged_sources={h.chunk.source_id for h in detail},
            )

        tagged = [
            h
            for h in self.store.search(
                vector, s.tag_top_k * widen, career_paths=paths or None, career_fields=fields or None
            )
            if h.score >= s.tag_similarity_floor
            and h.chunk.visibility in PUBLIC_VISIBILITY
            and h.chunk.source_id not in exclude
            and not unwanted & {*h.chunk.career_paths, *h.chunk.career_fields}  # 뺀 길의 선배에게는 자리를 먼저 주지 않는다
        ]
        if trim:
            tagged = tagged[: s.tag_top_k]
        tagged = [*detail, *tagged]
        merged = {h.chunk.chunk_id: h for h in [*tagged, *hits]}  # 같은 chunk 는 한 번만
        return Retrieval(
            hits=sorted(merged.values(), key=lambda h: h.score, reverse=True),
            tagged_sources={h.chunk.source_id for h in tagged},
        )

    def retrieve_in_time(
        self,
        vector: list[float],
        question: str,
        intent: IntentResult,
        exclude: set[str],
        unwanted: set[str],
        penalized: set[str],
    ) -> Retrieval:
        """
        시간 조건이 있는 검색 ("2023년 인터뷰", "최근 선배들").
        - 연도 범위: 글이 적어 Top-K 안에 그 연도의 글이 없을 수 있다. 그래서 넉넉히(time_scan_k) 꺼내 연도로 거른다.
          연도가 이미 관련성의 근거라 유사도 하한은 태그 검색과 같은 값(tag_similarity_floor)을 쓴다.
        - 최신순: 1등 점수에서 recent_margin 안쪽에 드는 글만 후보로 두고(주제와 먼 최신 글이 끼지 않게),
          글을 고를 때 날짜가 늦은 순으로 줄 세운다 (pick_posts by_date).
        - 주제 없는 질문(topic_free, "최근 인터뷰 정리해줘"): 유사도를 보지 않는다. 그 기간의 글을 글 목록에서
          날짜가 늦은 순으로 바로 고른다 (유사도가 글마다 고르게 퍼져서, 유사도로 거르면 최근 글이 빠진다).
          단 '의대' 같은 분야 상세 말이 있으면 주제가 있는 것으로 보고 평소처럼 한다.
        ⚠️ 검색 함수(match_chunks)는 조각을 50개까지만 돌려준다. 그래서 연도 범위 질문은 그 50개 안에 그 기간의 글이
          모자라면 글 목록(period_hits)으로 채운다. 안 그러면 글이 적은 해(2025년 조각 11개)를 "없다"고 답한다.
        글 하나에서는 TIME_CHUNKS_PER_POST 개까지만 남긴다. 태그·분야 상세·뺀 조건은 평소와 같다.
        """
        s = self.settings
        years = (intent.year_from, intent.year_to)
        has_years = years != (None, None)
        topic_free = intent.topic_free and not field_details_in(question)
        floor = s.tag_similarity_floor if has_years or topic_free else s.similarity_floor

        def usable(h: ScoredChunk) -> bool:
            c = h.chunk
            return (h.score >= floor and c.visibility in PUBLIC_VISIBILITY and c.source_id not in exclude
                    and in_years(c, *years))

        wanted = s.overview_max_posts if intent.overview else s.max_posts
        if topic_free:
            hits = self.period_hits(years, wanted, exclude, unwanted, s.similarity_floor)
            return Retrieval(hits=hits, by_date=True, max_posts=wanted if intent.overview else None)
        hits = [self.penalize(h, penalized) for h in self.store.search(vector, s.time_scan_k) if usable(h)]
        if has_years and len({h.chunk.source_id for h in hits}) < wanted:
            # 50개 안에 그 기간의 글이 모자라다 → 글 목록에서 채운다 (유사도로 찾은 글보다 뒤에 두려고 점수를 낮게)
            have = {h.chunk.source_id for h in hits}
            low = min((h.score for h in hits), default=s.similarity_floor) - 0.01
            hits += [h for h in self.period_hits(years, wanted, exclude | have, unwanted, low)]
        if intent.recent and hits and not topic_free:
            top = max(h.score for h in hits)
            hits = [h for h in hits if h.score >= top - s.recent_margin]
        hits = cap_per_post(hits, TIME_CHUNKS_PER_POST)

        paths, fields = intent.career_paths, intent.career_fields
        tagged: list[ScoredChunk] = []
        if s.tag_reserved_posts > 0 and (paths or fields):
            tagged = [
                h
                for h in self.store.search(vector, s.time_scan_k, career_paths=paths or None, career_fields=fields or None)
                if usable(h) and not unwanted & {*h.chunk.career_paths, *h.chunk.career_fields}
            ]
            tagged = cap_per_post(tagged, TIME_CHUNKS_PER_POST)
        top_score = hits[0].score if hits else s.similarity_floor
        detail = [h for h in self.detail_hits(question, top_score, exclude, unwanted) if in_years(h.chunk, *years)]
        tagged = [*detail, *tagged]
        merged = {h.chunk.chunk_id: h for h in [*tagged, *hits]}
        return Retrieval(
            hits=sorted(merged.values(), key=lambda h: h.score, reverse=True),
            tagged_sources={h.chunk.source_id for h in tagged},
            by_date=intent.recent,
            max_posts=s.overview_max_posts if intent.overview else None,
        )

    def period_hits(
        self, years: tuple[int | None, int | None], count: int, exclude: set[str], unwanted: set[str], score: float
    ) -> list[ScoredChunk]:
        """
        그 기간의 글을 날짜가 늦은 순으로 count 개 골라, 글마다 앞쪽 조각 TIME_CHUNKS_PER_POST 개를 score 점으로 준다.
        유사도를 보지 않는다. 학생이 뺀 길의 선배 글은 넣지 않는다. 저장소가 글 목록 조회를 못 하면 빈 목록.
        """
        find = getattr(self.store, "sources_in_period", None)
        if find is None:
            return []
        found: list[ScoredChunk] = []
        picked = 0
        # 이미 본 글·뺀 길의 글을 건너뛰어도 count 개가 남게 넉넉히 받는다
        for source_id in find(years[0], years[1], count + len(exclude) + EXCLUDE_SEARCH_FACTOR * count):
            if picked >= count:
                break
            if source_id in exclude:
                continue
            chunks = [
                c for c in self.store.get_chunks(source_id, list(range(1, TIME_CHUNKS_PER_POST + 1)))
                if c.visibility in PUBLIC_VISIBILITY and not unwanted & {*c.career_paths, *c.career_fields}
            ]
            if chunks:
                found += [ScoredChunk(chunk=c, score=score) for c in chunks]
                picked += 1
        return found

    def detail_hits(self, question: str, score: float, exclude: set[str], unwanted: set[str]) -> list[ScoredChunk]:
        """
        질문에 '의대'처럼 정식 태그가 없는 분야의 말이 있으면, 그 분야 상세 값(people.field_detail)을 가진 선배의 글에서
        그 말이 나오는 조각을 고른다 (글마다 최대 DETAIL_CHUNKS 개, 없으면 첫 조각).
        score: 붙일 점수. 이번 검색의 1등 점수를 준다 (학생이 콕 집어 물은 분야라 가장 앞에 둔다).
        저장소가 상세 값 찾기를 못 하면(테스트용 메모리 저장소) 빈 목록.
        """
        find = getattr(self.store, "sources_with_field_detail", None)
        details = field_details_in(question)
        if find is None or not details:
            return []
        found: list[ScoredChunk] = []
        for detail in details:
            pattern = FIELD_DETAIL_TERMS[detail]
            for source_id in find(detail):
                if source_id in exclude:
                    continue
                chunks = [
                    c for c in self.store.get_chunks(source_id, list(range(1, DETAIL_SCAN + 1)))
                    if c.visibility in PUBLIC_VISIBILITY and not unwanted & {*c.career_paths, *c.career_fields}
                ]
                picked = [c for c in chunks if pattern.search(c.content)][:DETAIL_CHUNKS] or chunks[:1]
                found += [ScoredChunk(chunk=c, score=score) for c in picked]
        return found

    def penalize(self, hit: ScoredChunk, unwanted: set[str]) -> ScoredChunk:
        """
        학생이 뺀 길·분야를 간 선배의 조각은 점수를 깎아 뒤로 보낸다 (아예 빼지는 않는다).
        "돈이 없어서 대학 못 간 선배" 에는 처음엔 못 갔다가 나중에 대학에 간 선배도 맞는 답일 수 있어서다.
        그런 선배가 쓰이면 답변 모델이 그 사실을 밝힌다 (generator 지시문 20번).
        """
        if unwanted and unwanted & {*hit.chunk.career_paths, *hit.chunk.career_fields}:
            return hit.model_copy(update={"score": hit.score - self.settings.exclude_penalty})
        return hit

    # ---- 3. 앞뒤 chunk 붙이고 글 단위로 묶기 ----
    def build_context(self, found: Retrieval | list[ScoredChunk]) -> list[ContextDoc]:
        if not isinstance(found, Retrieval):
            found = Retrieval(hits=list(found))
        hits = found.hits
        hit_indices: dict[str, set[int]] = {}
        first_chunk: dict[str, Chunk] = {}
        for h in hits:
            pid = h.chunk.source_id
            hit_indices.setdefault(pid, set()).add(h.chunk.chunk_index)
            first_chunk.setdefault(pid, h.chunk)

        if found.pinned_sources:  # 학생이 가리킨 선배의 글만, 가리킨 순서대로
            top_posts = [s for s in found.pinned_sources if s in hit_indices]
        else:
            top_posts = pick_posts(
                hits, found.max_posts or self.settings.max_posts, found.tagged_sources,
                self.settings.tag_reserved_posts, by_date=found.by_date,
            )
        window = self.settings.neighbor_window
        docs = []
        for pid in top_posts:
            wanted = sorted({i + d for i in hit_indices[pid] for d in range(-window, window + 1) if i + d >= 1})
            chunks = {c.chunk_index: c for c in self.store.get_chunks(pid, wanted)}
            for h in hits:  # 검색된 chunk 는 저장소 결과와 상관없이 꼭 넣는다
                if h.chunk.source_id == pid:
                    chunks.setdefault(h.chunk.chunk_index, h.chunk)
            ordered = [chunks[i] for i in sorted(chunks) if chunks[i].visibility in PUBLIC_VISIBILITY]
            head = first_chunk[pid]
            docs.append(
                ContextDoc(
                    source_id=pid,
                    title=public_title(head),  # L1·L2 는 제목을 넘기지 않는다
                    display_name=head.display_name,
                    published_at=head.published_at,
                    chunks=ordered,
                )
            )
        return docs

    @staticmethod
    def related_mentor_query(
        question: str, used: list[RagSource], given: dict[str, Chunk], intent: IntentResult | None = None
    ) -> str:
        """답변에 쓴 선배들의 길·분야를 멘토 추천에 넘길 말로 만든다 (학생의 말 + 길·분야 이름)."""
        tags = [t for s in used if s.chunk_id in given for t in [*given[s.chunk_id].career_paths, *given[s.chunk_id].career_fields]]
        if intent is not None:  # 학생이 뺀 길은 멘토 추천에도 빼라고 적어 보낸다
            tags = [t for t in tags if t not in excluded_tags(intent)]
        extra = exclusion_words(intent) if intent is not None else []
        # 선배들의 길은 질문 속 말이 아니다 → 표시(MENTOR_QUERY_SEP) 뒤에 붙인다 (멘토 추천 이유가 '질문 속'이라고 하지 않게)
        return join_mentor_query(question, [*mentor_words(tags), *extra])

    # ---- 멘토 요청 ----
    def head_chunks(self, source_ids: list[str]) -> list[Chunk]:
        """글마다 첫 조각 (그 글의 선배가 간 길·분야 태그를 읽는 데 쓴다). 읽지 못한 글은 건너뛴다."""
        heads: list[Chunk] = []
        for source_id in source_ids:
            try:
                found = [c for c in self.store.get_chunks(source_id, [1]) if c.visibility in PUBLIC_VISIBILITY]
            except Exception:
                logger.exception("앞 답변의 글을 읽지 못했어요 (%s) → 그 글 없이 진행", source_id)
                found = []
            heads += found[:1]
        return heads

    def no_more_mentor_query(self, question: str, source_ids: list[str]) -> str | None:
        """
        "여기까지예요" 답에서 멘토 추천에 넘길 말: 학생의 말 + 앞 답변에 나온 선배들이 간 길·분야.
        ("선배 C는 뭐 해?" 같은 말에는 주제 낱말이 없어서, 학생의 말만으로 고르면 아무 멘토나 나온다)
        앞 답변의 글이 없거나 길·분야를 읽지 못하면 None (화면은 학생의 말로 추천받는다).
        """
        targets = list(dict.fromkeys(source_ids))[:MAX_MENTOR_TARGETS]
        words = mentor_words([t for c in self.head_chunks(targets) for t in [*c.career_paths, *c.career_fields]])
        return join_mentor_query(question, words) if words else None

    def mentor_answer(self, intent: IntentResult, question: str, previous_source_ids: list[str], meta: dict) -> RagAnswer:
        """
        멘토·프로필·연락할 선배를 찾는 말에 대한 답. 화면이 이 글 아래에 멘토 카드를 그린다 (mentor_query 로 추천받는다).
        - 바로 앞 답변이 있으면, 그 답변에 나온 선배들이 간 길·분야와 같은 멘토를 고르게 한다.
          ("프로필 추천해줘"에는 주제 낱말이 없어서, 학생의 말만으로 고르면 아무 멘토나 나온다)
        - 학생이 답변 속 선배를 가리켰으면("첫 번째 선배") 그 선배의 길·분야만 쓰고, 그 선배 본인은 글로만 만날 수 있다고
          먼저 알린다. 인터뷰 선배와 멘토 목록은 이어져 있지 않다 (이어지면 여기서 그 멘토를 먼저 보여 주게 고친다).
        """
        targets = list(dict.fromkeys(previous_source_ids))[:MAX_MENTOR_TARGETS]
        index = intent.shown_index
        if intent.points_at_shown and index and 1 <= index <= len(targets):
            targets = [targets[index - 1]]
        heads = self.head_chunks(targets)
        words = mentor_words([t for c in heads for t in [*c.career_paths, *c.career_fields]])
        pointed = intent.points_at_shown and bool(heads)
        return RagAnswer(
            answer_type="off_topic",
            answer=MENTOR_POINTED_MESSAGE if pointed else MENTOR_MESSAGE,
            sources=[to_source(c) for c in heads] if pointed else [],  # 가리킨 선배의 글 (원문 링크)
            mentor_query=join_mentor_query(intent.standalone_question or question, [*mentor_query_extra(intent), *words]),
            **meta,
        )

    # ---- 전체 ----
    def answer(
        self,
        question: str,
        previous_question: str | None = None,
        previous_answer: str | None = None,
        seen_source_ids: list[str] | None = None,
        safety_notice_shown: bool = False,
        crisis_notice_shown: bool = False,
        more_hint_shown: bool = False,
        previous_source_ids: list[str] | None = None,
        progress: Callable[[dict], None] | None = None,
        previous_source_labels: list[str] | None = None,
        senior_labels: list[tuple[str, str]] | None = None,
        seen_chunk_ids: list[str] | None = None,
    ) -> RagAnswer:
        """
        previous_question: 같은 대화의 바로 앞 질문. "더 자세히 알려줘" 같은 이어지는 질문을 이해하는 데 쓴다.
        previous_answer: 그 질문에 꾸로록이 한 답. 이어지는 질문일 때만 답변 모델에 보여 줘서 같은 말을 되풀이하지 않게 한다.
        seen_source_ids: 이 대화에서 이미 보여 준 글 번호. "다른 선배 얘기도 들려줘"일 때 그 글을 빼고 찾는다.
        safety_notice_shown: 이 대화에서 위기 안내를 이미 보여 줬는지. 지금은 쓰지 않는다 (상담 전화번호를 어떤 문구에도 넣지 않는다).
        crisis_notice_shown: 이 대화에서 위기 안내 전체 문구를 이미 보여 줬는지. true 일 때만 위기 안내를 짧게 준다.
        more_hint_shown: 이 대화에서 "다른 선배 이야기도 더 있어요"를 이미 보여 줬는지. 대화당 한 번만 붙인다.
        previous_source_ids: 바로 앞 답변에 쓴 글 번호 (화면에 보인 순서). 멘토 요청에서 '그 선배와 비슷한 멘토'를 고르는 데 쓴다.
        previous_source_labels: 그 글들의 선배 라벨 ("선배 A", 같은 순서). 학생이 앞 답변의 선배를 가리켜 다시 물으면
          ("선배 C는 대학에 갔어?") 그 선배의 글로 답하고, 답에서도 같은 라벨로 부른다 (app/rag/pointing.py).
        senior_labels: 이 대화에서 글마다 보여 준 선배 라벨 [(글 번호, "선배 C")]. 한 대화 안에서는 같은 글에 같은 라벨을 쓴다:
          앞에서 '선배 C'였던 글은 이번 답에서도 '선배 C', 처음 나오는 글은 아직 쓰지 않은 글자 (예: D 부터).
        seen_chunk_ids: 이 대화의 앞 답변들이 근거로 삼은 조각 번호. 그 조각이 이번에도 넘어가면 답변 모델에
          '이미 보여 준 내용'이라고 알려서 같은 문장을 되풀이하지 않게 한다 (generator 지시문 23번).
        progress: 진행 단계를 받을 함수 (/ask/stream 이 화면에 흘려 보낸다). None 이면 알리지 않는다.
          선배 글을 찾아 답하는 길에서만 두 번 부른다 (고정 문구로 끝나는 길은 금방 끝나서 알리지 않는다):
            {"stage": "searching", "format": 답의 모양 | None, "topic": 질문 주제 | None}  검색 시작 (질문 분석 직후)
            {"stage": "writing", "posts": 넘긴 글 수, "seniors": 그 글의 선배 수}       답변 모델을 부르기 직전
        """
        # 처리 과정을 trace 에 적어 결과에 붙인다 (질문 기록용. 응답에는 나가지 않는다)
        trace = AnswerTrace(settings={name: getattr(self.settings, name) for name in TRACED_SETTINGS})
        with timed(trace, "total"):
            result = self._answer(
                trace,
                question,
                previous_question,
                previous_answer,
                seen_source_ids,
                safety_notice_shown,
                crisis_notice_shown,
                more_hint_shown,
                previous_source_ids,
                progress,
                previous_source_labels,
                senior_labels,
                seen_chunk_ids,
            )
        result.trace = trace
        return result

    def _answer(
        self,
        trace: AnswerTrace,
        question: str,
        previous_question: str | None,
        previous_answer: str | None,
        seen_source_ids: list[str] | None,
        safety_notice_shown: bool,
        crisis_notice_shown: bool,
        more_hint_shown: bool,
        previous_source_ids: list[str] | None,
        progress: Callable[[dict], None] | None = None,
        previous_source_labels: list[str] | None = None,
        shown_labels: list[tuple[str, str]] | None = None,  # answer() 의 senior_labels (generator.senior_labels 함수와 이름이 겹쳐서 다르게 부른다)
        seen_chunk_ids: list[str] | None = None,
    ) -> RagAnswer:
        """answer() 의 본체. trace 에는 '어느 길로 끝났는지'와 검색·시간·토큰을 적는다."""
        meta: dict = {}

        def safety(route: str) -> RagAnswer:
            # 위기 안내는 항상 고정 문구다 (모델이 쓰지 않는다). 전체 문구를 이미 보여 줬을 때만 짧게 다시 준다
            trace.route, trace.emotional_state = route, "T0"
            trace.fixed_reply = "safety_short" if crisis_notice_shown else "safety"
            return RagAnswer(
                answer_type="safety",
                answer=safety_message(crisis_notice_shown),
                safety_notice=True,
                crisis_notice=True,
                **meta,
            )

        is_follow_up = False
        seen = set(seen_source_ids or [])
        pointed: list[Pointed] = []  # 학생이 가리킨 앞 답변의 선배 (검색 직전에 채운다)

        def no_evidence() -> RagAnswer:
            # 방금 답을 받고 이어서 물은 학생에게는 "자료가 없어요"가 아니라 "여기까지예요"로 안내한다
            trace.fixed_reply = "no_more" if is_follow_up else "no_evidence"
            if is_follow_up:
                # 아래에 그리는 멘토 카드는 앞 답변의 선배(가리켰으면 그 선배)와 같은 길·분야의 멘토로 고르게 한다
                try:
                    targets = [p.source_id for p in pointed] or list(previous_source_ids or [])
                    query = self.no_more_mentor_query(question, targets)
                except Exception:  # 멘토 추천에 넘길 말을 못 만들어도 안내는 나가야 한다
                    logger.exception("여기까지예요: 멘토 추천에 넘길 말을 만들지 못했어요 → 학생의 말로 추천")
                    query = None
                return RagAnswer(answer_type="no_evidence", answer=NO_MORE_MESSAGE, no_more=True, mentor_query=query, **meta)
            return RagAnswer(answer_type="no_evidence", answer=NO_EVIDENCE_MESSAGE, **meta)

        # T0 (급박한 위기): 정규식에 걸리면 모델을 부르지 않고 바로 안내한다 (모델이 실패해도 작동해야 한다)
        if looks_like_crisis(question):
            return safety("crisis_regex")
        # 위기 안내 바로 뒤의 짧은 말 ("응", "고마워"): 인사 규칙·의도 분석보다 먼저 받는다 (A2, 민감 기록)
        if is_crisis_followup(question, previous_answer):
            trace.route, trace.fixed_reply, trace.emotional_state = "crisis_followup", "crisis_followup", "T0"
            return RagAnswer(answer_type="off_topic", answer=CRISIS_FOLLOWUP_MESSAGE)

        # 감정 안내의 버튼을 누른 경우 (app/rag/intent.py 의 BTN_*)
        pressed = question.strip()
        if pressed in LISTEN_BUTTONS:  # 한 번 적어 달라고만 한다. 적어 준 말은 다시 단계 판정을 거친다
            trace.route, trace.fixed_reply = "listen_button", "listen"
            return RagAnswer(answer_type="off_topic", answer=LISTEN_MESSAGE)
        if pressed in BUTTON_QUESTIONS:  # "선배들 이야기 들어볼래요" → 정해 둔 질문으로 찾는다
            question, previous_question, previous_answer = BUTTON_QUESTIONS[pressed], None, None
        asked = question  # 학생이 실제로 한 말 (아래에서 question 은 고쳐 쓴 질문으로 바뀔 수 있다). 가리킨 선배를 찾는 데 쓴다

        with timed(trace, "intent"):
            intent = self.analyze_intent(question, previous_question)
        if intent is not None and intent.usage is not None:
            trace.usage["intent"] = intent.usage
        if intent is not None and intent.decided_by:  # 규칙이 인사로 정했다 (예: "rule:bye") → 질문 기록의 intent_model 칸
            trace.intent_stage = intent.decided_by
        if intent is None and self.intent_analyzer is not None and has_emotion_word(question):
            # 분석이 실패했는데 감정 낱말이 있다 → 안전한 쪽(T1: 어른 연결 권유)으로 답한다
            intent = IntentResult(intent="unclear", emotional_state="T1")
        meta = {"intent": intent.intent, "user_context": intent.user_context, "title": intent.title} if intent else {}
        if intent is not None:
            trace.emotional_state = intent.emotional_state
        if intent is not None and intent.safety_concern:
            # 정규식이 놓친 돌려 말한 위기 표현("요즘 다 그만두고 싶어")도 T0 → 다른 어떤 문구보다 먼저 본다
            return safety("crisis_intent")
        # T1·T2·T3·T5: 감정을 받아 주는 고정 문구 (검색·큰 모델 호출 없음). T4 는 아래에서 선배 이야기로 답한다
        emotional = emotional_reply_for(intent, safety_notice_shown, question) if intent is not None else None
        if emotional is not None:
            trace.route, trace.fixed_reply = "emotional", intent.emotional_state
            return RagAnswer(
                answer_type="off_topic",
                answer=emotional.text,
                follow_ups=emotional.follow_ups,
                safety_notice=emotional.safety_notice,
                **meta,
            )
        preface = preface_for(intent) if intent is not None else None
        if intent is not None and intent.standalone_question:
            question = intent.standalone_question  # 이어지는 질문은 앞 질문과 합쳐 고쳐 쓴 것으로 찾고 답한다
            is_follow_up = True
            trace.is_follow_up, trace.standalone_question = True, question
        if intent is not None:  # 부정 표현("대학 못 간")·동음이의어("자기개발")를 규칙으로 한 번 더 본다
            apply_conditions(intent, question)
            if is_follow_up:  # 고쳐 쓴 질문에서 빠진 "~말고"의 주제를 학생이 실제로 한 말에서 찾는다
                add_put_aside(intent, asked)
        # 멘토·프로필·연락할 선배를 찾는 말: 인터뷰 검색·답변 모델을 건너뛰고 멘토 카드를 보여 준다
        if intent is not None and intent.intent == "mentor_request":
            result = self.mentor_answer(intent, question, previous_source_ids or [], meta)
            trace.route = "mentor"
            trace.fixed_reply = "mentor_pointed" if result.answer == MENTOR_POINTED_MESSAGE else "mentor"
            return result
        # 인사·서비스 소개·잡담·막연한 고민·범위 밖 질문은 고정 문구로 끝낸다 (검색·큰 모델 호출 없음)
        if intent is not None:
            fixed = fixed_reply_for(intent)
            if fixed is not None:
                trace.route = "fixed"
                trace.fixed_reply = f"about:{fixed.about_aspect}" if fixed.about_aspect else intent.intent
                if intent.intent == "out_of_scope":
                    trace.fixed_reply = f"oos:{intent.oos_kind or 'other'}"  # 질문 기록에는 종류만 (예: oos:theory)
                if fixed.about_aspect in ASPECT_FACTS and self.about_writer is not None:
                    fixed = self.write_about(fixed, question, previous_answer if previous_question else None, trace)
                return RagAnswer(
                    answer_type="off_topic",
                    answer=fixed.text,
                    about_aspect=fixed.about_aspect,
                    follow_ups=fixed.follow_ups,
                    emphasis=fixed.emphasis,
                    # 멘토·프로필을 찾는 말이면 화면이 멘토 카드를 그린다 (인터뷰 검색·답변 모델은 건너뛴다)
                    mentor_query=mentor_query(intent, question) if intent.intent == "mentor_request" else None,
                    **meta,
                )

        report(progress, searching_event(intent))
        try:
            # '다른 선배'를 찾는 말이면 이미 보여 준 글은 빼고 찾는다 ("더 자세히"는 같은 글을 다시 써야 하므로 빼지 않는다)
            wants_other = bool(is_follow_up and intent and intent.wants_other and seen)
            # 앞 답변의 선배를 가리켜 다시 물었으면("선배 C는 대학에 갔어?") 그 선배의 글로 답한다 (app/rag/pointing.py).
            # 검색만으로는 그 글이 다시 걸린다는 보장이 없어서, 다른 선배가 답으로 나오거나 "여기까지예요"가 나왔다.
            # 이 대화에서 글마다 이미 보여 준 라벨 (화면이 보낸 것). 같은 글은 뒤의 답에서도 같은 라벨로 부른다
            known = label_map(shown_labels)
            pointed = (
                []
                if intent is not None and intent.wants_other
                else pointed_seniors(asked, previous_source_ids, previous_source_labels, known)
            )
            for senior in pointed:  # 화면이 라벨을 보내지 않았어도(예전 화면) 가리킨 선배는 앞 답변의 라벨 그대로 부른다
                known.setdefault(senior.source_id, senior.label)
            if pointed and not is_follow_up:  # 앞 답변을 가리켰으니 이어지는 질문이다 (고쳐 쓴 질문이 없어도)
                is_follow_up = trace.is_follow_up = True
            with timed(trace, "retrieve"):  # 질문 임베딩 + 검색
                found = self.retrieve(
                    question,
                    intent,
                    exclude_sources=seen if wants_other else None,
                    pin_sources=[p.source_id for p in pointed] or None,
                )
            if not found.hits and intent is not None and (intent.year_from or intent.year_to):
                # 그 연도의 글이 하나도 없다 → 답변 모델을 부르지 않고 기간을 바꿔 보라고 안내한다
                trace.retrieval = retrieval_record(found, [], intent, wants_other)
                trace.fixed_reply = "no_time_match"
                return RagAnswer(answer_type="no_evidence", answer=NO_TIME_MATCH_MESSAGE, **meta)
            if not found.hits and (wants_other or not self.settings.classify_when_no_hits):
                trace.retrieval = retrieval_record(found, [], intent, wants_other)
                return no_evidence()
            with timed(trace, "context"):  # 검색된 조각의 앞뒤 조각 붙이기
                docs = self.build_context(found)
            # 보여 준 적 있는 글은 그때의 라벨로, 새 글은 아직 안 쓴 글자로 답변 모델에 넘긴다
            # (학생이 '선배 C'를 물었으면 답도 '선배 C'. 앞 답변을 함께 넘길 때 그 안의 라벨과도 어긋나지 않는다)
            assigned = labels_for_posts([doc.source_id for doc in docs], known) if known else None
            if assigned is None:
                known = {}  # 보여 준 라벨이 없거나 남은 글자가 모자란다 → 예전처럼 A 부터 매긴다
            for doc in docs:
                doc.label = assigned[doc.source_id] if assigned else None
            # 이 대화의 앞 답변에 이미 쓰인 조각을 표시한다 → 답변 모델이 같은 문장을 되풀이하지 않는다 (지시문 23번)
            already = frozenset(seen_chunk_ids or [])
            for doc in docs:
                doc.shown_chunk_ids = already & {c.chunk_id for c in doc.chunks}
            trace.retrieval = retrieval_record(found, docs, intent, wants_other)
            report(progress, writing_event(docs))
            # 답변 모델에도 고친 말("자기개발" → "자기계발")로 묻는다. 그대로 두면 '개발' 이야기로 끌려간다
            question = normalize_for_search(question)
            with timed(trace, "generate"):  # 답변 모델
                if intent is None:
                    output = self.generator.generate(question, docs)
                elif is_follow_up and previous_answer:
                    output = self.generator.generate(question, docs, intent=intent, previous_answer=previous_answer)
                else:
                    output = self.generator.generate(question, docs, intent=intent)
            if output.usage is not None:
                trace.usage["answer"] = output.usage
        except Exception as err:
            # 학생에게는 안내 문구만, 원인(전체 오류 내용)은 서버 로그에
            logger.exception("RAG 답변 실패 → 임시 안내로 대신 답함")
            trace.route, trace.fixed_reply = "error", "temporary_error"
            # 질문 기록에는 어느 단계에서 어떤 종류의 오류였는지만 남긴다 (서버 로그는 오래 보관되지 않는다).
            # timed 는 실패한 단계의 시간도 적으므로, 시간이 적힌 단계 중 가장 뒤의 것이 실패한 단계다
            trace.error_stage = next((s for s in ("generate", "context", "retrieve") if s in trace.timings), "retrieve")
            trace.error_type = error_name(err)
            return RagAnswer(answer_type="no_evidence", answer=TEMPORARY_ERROR_MESSAGE, failed=True, **meta)

        if output.answer_type == "safety":
            return safety("crisis_generator")
        if output.answer_type == "off_topic":
            trace.fixed_reply = "off_topic"
            return RagAnswer(answer_type="off_topic", answer=OFF_TOPIC_MESSAGE, **meta)
        if output.answer_type == "no_evidence" or not docs:
            return no_evidence()

        # ---- 5. 카드 조립: 근거 없는 조각·카드를 버리고, 카드마다 출처를 붙인다 (app/rag/cards.py) ----
        given = {c.chunk_id: c for doc in docs for c in doc.chunks}
        greeted = bool(intent and intent.has_greeting)
        # 답의 모양은 질문 유형이 정한다 (의도 분석): 방법·팁형 → 문단형, 혼합형 → 문단 + 카드, 그 밖 → 카드형.
        # 모델이 그 모양으로 쓰지 않았으면 쓴 것으로 답한다 (답이 사라지지 않게).
        wanted = intent.answer_format if intent else "cards"
        structured = None
        if wanted == "paragraph" and output.summary:
            structured = assemble_summary(output, given, to_source, greeted=greeted)
        if structured is None:
            structured = assemble_cards(output, given, to_source, greeted=greeted)
            if structured is not None and wanted == "mixed":  # 카드 위에 공통 방법 문단을 얹는다
                structured.summary, _ = valid_summary(output, given, MAX_MIXED_SUMMARY_PARAGRAPHS)
        if structured is None and output.summary:  # 카드가 모두 버려졌는데 문단은 살아 있으면 문단으로 답한다
            structured = assemble_summary(output, given, to_source, greeted=greeted)
        if structured is None:  # 근거가 확인된 카드·문단이 하나도 없다 → 출처 없는 답변은 내보내지 않는다
            return no_evidence()

        # 맺음말의 "다른 선배 이야기도 더 있어요"는 시스템이 붙인다 (모델은 더 있는지 알 수 없다). 세 조건을 모두 만족할 때만:
        #   1) 질문이 특정 길·분야의 선배를 찾는다 (의도 분석이 태그를 뽑았다)
        #   2) 그 태그에 맞는 선배의 글이 아직 보여 주지 않은 채로 남아 있다
        #   3) 이 대화에서 아직 이 말을 한 적이 없다
        # (예전 기준 '안 쓴 글이 하나라도 있으면'은 답변의 97% 에 붙어서 의미가 없었다 → 2026-11-23 측정)
        if output.topic_match == "indirect":  # "대신 ~ 이야기가 있어요."를 머리말 아래 작은 제목으로 올린다
            structured = lift_sub_headline(structured, output.compare)
        # 별명 대신 '선배 A/B/C' 라벨을 붙인다 (카드 제목·본문·출처가 같은 라벨을 쓴다)
        doc_labels = {d.source_id: d.label or default for d, default in zip(docs, senior_labels(len(docs)))}
        # 이 대화에서 이미 보여 준 글은 라벨을 다시 매기지 않는다 (같은 글 = 같은 라벨)
        structured = apply_senior_labels(structured, doc_labels, known=known)
        structured = apply_interview_tense(structured)  # '지금은 ~' → '인터뷰 당시에는 ~' (카드 본문은 1인칭 과거형이라 빼고)
        # 머리말 위 작은 회색 한 줄: "선배 이야기 N개를 찾았어요" / "앞의 선배 이야기를 이어서 가져왔어요" (카드가 있을 때만)
        structured.result_line = result_line_for(structured, is_follow_up, previous_source_ids or [])
        # 카드 본문이 원문을 얼마나 그대로 옮겼는지 (가장 긴 연속 일치 글자 수). 지금은 기록만 한다. 숫자만 찍고 글은 찍지 않는다
        trace.copy_lengths = card_copy_lengths(structured, given)
        if trace.copy_lengths:
            logger.info("카드 본문 최장 일치 글자 수: %s", trace.copy_lengths)
        used =[s for card in structured.cards for s in card.sources] + structured.summary_sources
        shown = seen | {s.source_id for s in used}
        has_more = not more_hint_shown and bool(found.tagged_sources - shown)
        structured.closing = with_more_hint(structured.closing, has_more)

        indirect = output.topic_match == "indirect"
        # 전체 출처 = 카드(또는 정리형 문단)의 출처를 순서대로 모은 것 (같은 chunk 는 한 번만)
        all_sources = {s.chunk_id: s for s in used}
        trace.used_chunk_ids = list(all_sources)
        return RagAnswer(
            answer_type="answer",
            answer="\n\n".join(filter(None, [preface, compose_text(structured)])),
            preface=preface,
            sources=list(all_sources.values()),
            structured=structured,
            more_hint=has_more,
            answer_format="mixed" if structured.cards and structured.summary else "paragraph" if structured.summary else "cards",
            question_type=intent.question_type if intent else None,
            # 글이 물은 주제를 직접 다루지 않으면(유형 F) 솔직히 밝힌 답변 아래에 멘토도 함께 보여 준다
            topic_indirect=indirect,
            mentor_query=self.related_mentor_query(question, used, given, intent) if indirect else None,
            **meta,
        )


_MORE_CLAIM = re.compile(r"[^.!?]*(다른|또 다른)[^.!?]*더 있[^.!?]*[.!?]?\s*")


def with_more_hint(closing: str | None, has_more: bool) -> str | None:
    """모델이 쓴 '더 있어요' 문장은 지우고, 실제로 남은 글이 있을 때만 시스템 문구를 붙인다."""
    text = _MORE_CLAIM.sub("", closing or "").strip()
    if has_more:
        text = f"{text} {MORE_STORIES_HINT}".strip()
    return text or None


def build_pipeline_from_env(settings: RagSettings | None = None, local_chunks_path: str | None = None) -> RagPipeline:
    """
    실제 서비스용 파이프라인을 만든다. (API 키가 .env 에 있어야 한다)
    local_chunks_path 를 주면 Supabase 대신 그 jsonl 파일(임베딩 포함)을 메모리에 올려 검색한다.
    """
    from app.rag.embedding import OpenAIEmbedder
    from app.rag.generator import ClaudeGenerator
    from app.rag.about_writer import ClaudeAboutWriter
    from app.rag.intent import ClaudeIntentAnalyzer
    from app.rag.store import InMemoryVectorStore, SupabaseVectorStore

    s = settings or RagSettings.from_env()
    store = (
        InMemoryVectorStore.from_jsonl(local_chunks_path)
        if local_chunks_path
        else SupabaseVectorStore(timeout=s.store_timeout_seconds, max_retries=s.store_max_retries)
    )
    analyzer = ClaudeIntentAnalyzer(s.intent_model, timeout=s.intent_timeout_seconds) if s.intent_enabled else None
    writer = ClaudeAboutWriter(s.about_model, timeout=s.about_timeout_seconds) if s.about_generation else None
    return RagPipeline(
        intent_analyzer=analyzer,
        about_writer=writer,
        embedder=OpenAIEmbedder(
            s.embedding_model, timeout=s.embedding_timeout_seconds, max_retries=s.embedding_max_retries
        ),
        store=store,
        generator=ClaudeGenerator(
            s.claude_model,
            s.claude_effort,
            s.claude_max_tokens,
            s.claude_use_fallbacks,
            timeout=s.claude_timeout_seconds,
            max_retries=s.claude_max_retries,
        ),
        settings=s,
    )
