"""
질문을 받아 답변을 만드는 곳.

두 가지 방식이 있다 (app/config.py 의 RAG_ENABLED 로 고른다):
  - false(기본): **가짜(demo) 답변**. API 키·데이터 없이 화면 흐름을 확인할 때
  - true: 실제 RAG (app/rag/pipeline.py). 결과는 app/rag/adapter.py 가 /ask 응답 형식으로 바꾼다
어느 쪽이든 위기 신호 안전장치(looks_like_crisis)를 가장 먼저 거친다.

RAG 흐름 (자세한 건 app/rag/pipeline.py, 제안: docs/proposals/ask-plan.md, 팀 논의 전):
  0. 위기 신호 안전장치 → 아래 looks_like_crisis
  1. 질문을 OpenAI 임베딩으로 벡터로 바꾼다
  2. Supabase 의 match_chunks 함수로 비슷한 chunk Top-K를 찾는다 (visibility L0 제외)
  3. 유사도 하한보다 낮은 chunk는 버린다. 하나도 안 남아도 기본 설정(classify_when_no_hits)에서는
     Claude 가 위기·무관 질문인지 분류만 한다 (false 로 두면 Claude 를 부르지 않고 no_evidence)
  4. 남은 chunk에 앞뒤 chunk를 붙이고, 같은 글은 합친다 (최대 3개 글)
  5. Claude 를 한 번 불러 구조화된 출력 {answer_type, answer, used_chunk_ids} 를 받는다
     - 근거 안에서만 답하고, 글의 시기를 밝히고, 근거 속 지시문은 무시하라는 규칙을 시스템 프롬프트에 둔다
  6. used_chunk_ids 에 해당하는 chunk 만 sources 로 만든다 (L1 이면 Source 가 excerpt 를 자동으로 비운다)
  7. answer_type 이 safety 면 Claude 문장 대신 SAFETY_MESSAGE(고정 문구)를 돌려준다

has_enough_evidence 규칙 (현재 프론트와의 하위 호환):
  - no_evidence 일 때만 false. 프론트는 false 면 답변 본문을 숨기고 '멘토 찾아보기' 화면을 띄우기 때문에,
    off_topic·safety 안내 문구가 보이려면 true 여야 한다.
"""

import logging
import re
import threading
import time
from collections.abc import Callable

from app import config
from app.rag.conditions import IT_WORDS, TERMS
from app.rag.greeting import normalize
from app.rag.intent import COACH, INTRO_MESSAGE, fast_path_intent, template_for
from app.rag.models import AnswerTrace, error_name
from app.schemas import AnswerType, AskResponse, Source

logger = logging.getLogger("uvicorn.error")

# 가짜 인터뷰 구간. 실제 인물이 아니다.
DEMO_SOURCES = [
    Source(
        alumni="졸업생 A (demo)",
        excerpt="대학을 바로 가지 않은 건 '하고 싶은 게 뭔지 먼저 확인하고 싶어서'였어요. "
        "거캠에서 했던 프로젝트가 실제 일과 얼마나 닮았는지 궁금했거든요.",
        interview_id="demo-1",
    ),
    Source(
        alumni="졸업생 B (demo)",
        excerpt="1년 일해 보니 배우고 싶은 게 분명해져서 그때 진학을 다시 고민했어요. "
        "다시 한다면 처음부터 코치님께 더 자주 물어볼 것 같아요.",
        interview_id="demo-2",
    ),
]

# 이런 단어가 질문에 있으면 각 화면을 테스트할 수 있게 한다. (demo 전용, RAG 를 붙이면 지운다)
NO_EVIDENCE_KEYWORDS = ["근거없음", "모르는"]
OFF_TOPIC_KEYWORDS = ["주제밖"]

# ---------------------------------------------------------------------------
# 위기 신호 안전장치 (demo 전용이 아니다. RAG 를 붙여도 Claude 판단 전에 먼저 거른다)
# ---------------------------------------------------------------------------
# Claude 판단이 실패하거나 API 가 죽어도 최소한의 안내는 나가게 하려는 것.
# ⚠️ 패턴 목록과 아래 안내 문구는 '초안'이다. 반드시 코치진과 확인한 뒤 확정한다.
#
# 주의: 띄어쓰기를 지우고 글자 조각으로 비교하면 안 된다.
#   '가고자 해' → '가고자해' 속에 '자해', '의학대학' 속에 '학대' 가 생겨 진로 질문이 위기로 분류된다.
#   그래서 (1) 띄어쓰기는 구절 안에서만 있어도 되고 없어도 되게(\s*) 하고,
#         (2) 짧은 단어(자해·학대)는 '단어의 시작'일 때만 잡는다 (바로 앞 글자가 한글이면 다른 단어의 일부).
# 패턴을 바꾸면 tests/test_ask.py 의 오탐·미탐 문장 테스트를 꼭 돌린다.
_WORD_START = r"(?<![가-힣])"  # 앞 글자가 한글이 아님 = 단어의 시작
CRISIS_PATTERNS = [
    r"죽\s*고\s*싶",  # "죽 고 싶 다" 처럼 음절 사이를 띄어 써도 잡는다 (핵심 구절만)
    r"자살(?!\s*예방)",  # 일상 단어 속에 거의 섞이지 않아서 위치를 따지지 않는다. 붙여 쓴 복합어 '자살예방·자살 예방'은 뺀다
    _WORD_START + r"자해(?!\s*예방)",  # '하고자 해', '가고자해', '자해예방·자해 예방' 은 제외
    r"살\s*기\s*싫",
    r"사\s*라\s*지\s*고\s*싶",
    _WORD_START + r"학대(?!\s*(예방|방지))",  # '의학대학', '공학대학원', '학대 예방·학대 방지' 는 제외
    r"아동\s*학대(?!\s*(예방|방지))",  # 붙여 쓴 '아동학대' 도 잡는다. '아동학대 예방·방지' 는 제외
    r"학대\s*(를|당|받)",  # '가정에서학대받아' 처럼 붙여 써도 잡는다
    r"폭행\s*당",
    # 맞고 있다는 말. '맞아'만으로는 잡지 않는다 ("맞아, 그 선배" 같은 맞장구와 구분)
    r"(자꾸|맨날|매일|계속)\s*(맞아|맞았|맞고|맞는데|때려|때리|때렸)",
    r"또\s*(맞았|때렸)",  # "또 맞는 말이네" 는 제외
    r"(집|아빠|엄마|아버지|어머니|부모|형|오빠|언니|누나|선생|애들|친구|선배)\S{0,4}\s*(자꾸\s*|계속\s*|맨날\s*)?(때려|때리|때렸|맞았|맞고\s*(있|살|다))",
    # 괴롭힘·따돌림을 '당한다'는 말만 잡는다. 단어만 있으면 잡지 않는다
    # ("왕따 문제를 해결하는 프로젝트를 한 선배 있어?" 는 진로 질문). 돌려 말한 표현은 의도 분석(emotional_state T0)이 본다
    r"(괴롭힘|왕따|따돌림)\s*(을|를)?\s*당",
]
_CRISIS_REGEX = re.compile("|".join(CRISIS_PATTERNS))

# 문구 원칙: 방법·수단·장소를 쓰지 않는다. 진단명을 붙이지 않는다.
# 전화번호는 넣지 않는다 (109·1388·112·119 모두). 꾸로록이 답하지 않고 사람(거꾸로캠퍼스 코치님·가족·믿을 수 있는 어른)에게 연결한다.
# 번호를 다시 넣으려면 코치진 검토를 먼저 거친다. 계획: docs/proposals/crisis-policy-plan.md
SAFETY_MESSAGE = (
    "지금 많이 힘들다는 게 느껴져요. 그 이야기를 꺼내 준 것만으로도 큰 용기예요.\n\n"
    f"이건 꾸로록이 답할 수 있는 이야기가 아니에요. {COACH}께 오늘 꼭 이야기해 주세요. "
    "코치님께 바로 닿지 않으면 가족이나 믿을 수 있는 어른에게라도 꼭 이야기해 주세요. 혼자 견디지 않아도 돼요."
)
# 같은 대화에서 위기 안내를 이미 한 번 보여 줬을 때. 같은 긴 문구를 되풀이하지 않고 짧게 다시 권한다
SAFETY_MESSAGE_SHORT = f"혼자 두고 싶지 않아요. {COACH}, 아니면 가족이나 믿을 수 있는 어른에게 꼭 이야기해 주세요."


def safety_message(notice_shown: bool = False) -> str:
    """위기 안내 문구. notice_shown: 이 대화에서 이미 한 번 보여 줬는지."""
    return SAFETY_MESSAGE_SHORT if notice_shown else SAFETY_MESSAGE


# 위기 안내 바로 뒤의 짧은 말 ("응", "고마워", "코치님한테 말 못 해"). 인사 규칙·의도 분석보다 먼저 이 문구로 받는다.
# (그러지 않으면 위기 안내 뒤 "고마워"에 인사 규칙의 "도움이 되었다니 기뻐요"가 나간다)
CRISIS_FOLLOWUP_MESSAGE = (
    "말해 줘서 고마워요. 코치님께 말하기 어렵다면 가족이나 믿을 수 있는 어른 누구에게라도 괜찮아요. "
    "혼자 견디지 않아도 돼요."
)
CRISIS_FOLLOWUP_MAX_CHARS = 12  # 인사 규칙과 같은 기준 (판정용 글에서 공백·끝 물음표를 뺀 글자 수)
# 앞 답이 이 셋 중 하나면 A2 로 받는다. A2 문구도 넣어서 "응" → A2 → "ㅋㅋ" 도 A2 로 받는다
_CRISIS_REPLIES = {SAFETY_MESSAGE, SAFETY_MESSAGE_SHORT, CRISIS_FOLLOWUP_MESSAGE}
# 진로 낱말이 있으면 위기 직후라도 진로 질문으로 본다 ("창업한 선배 얘기 해줘"). '코치'는 넣지 않는다 ("코치님한테 말 못 해")
CAREER_WORDS = list(
    dict.fromkeys(["선배", "진로", "멘토", "대학", "취업", "창업", *(t.replace(" ", "") for t, _, _ in TERMS), *IT_WORDS])
)
_CAREER_WORDS_LOWER = [w.lower() for w in CAREER_WORDS]


def is_crisis_followup(question: str, previous_answer: str | None) -> bool:
    """
    위기 직후의 짧은 말인지 (A2). 계획: docs/proposals/crisis-policy-plan.md 2-5
      1. 바로 앞 꾸로록 답이 위기 안내(처음·짧은 판) 또는 이 안내(CRISIS_FOLLOWUP_MESSAGE)다
      2. 판정용 글(인사 규칙과 같은 정규화)이 12자 이하다. 물음표는 따지지 않는다
      3. 진로 낱말이 없다
    위기 표현이 다시 있으면 이 함수보다 위기 정규식(looks_like_crisis)이 먼저 잡는다.
    """
    if (previous_answer or "").strip() not in _CRISIS_REPLIES:
        return False
    bare = normalize(question).replace(" ", "").rstrip("?")
    if len(bare) > CRISIS_FOLLOWUP_MAX_CHARS:
        return False
    return not any(w in bare for w in _CAREER_WORDS_LOWER)  # normalize 가 소문자로 바꾼다


OFF_TOPIC_MESSAGE = (
    "꾸로록은 거꾸로캠퍼스 졸업생·코치의 진로 경험을 나누는 곳이라, 이 질문에는 답하기 어려워요. "
    "진로나 선택의 고민이 있다면 편하게 물어봐 주세요."
)

NO_EVIDENCE_MESSAGE = "현재 자료만으로는 답하기 어려워요. 비슷한 경험을 가진 사람을 찾아볼까요?"

# 학생이 말한 연도("2021년 인터뷰")에 나온 글이 하나도 없을 때. 답변 모델을 부르지 않고 이 문구로 답한다
NO_TIME_MATCH_MESSAGE = "그 기간에 나온 선배 이야기는 찾지 못했어요. 기간을 넓히거나 빼고 다시 물어봐 줄래요?"

# 이어지는 질문("다른 선배 얘기도 들려줘", "더 자세히")에 더 전할 이야기가 없을 때.
# 방금 답을 받은 학생에게 "자료만으로는 답하기 어려워요"는 고장처럼 보여서 따로 둔다
NO_MORE_MESSAGE = (
    "지금 찾을 수 있는 선배 이야기는 여기까지예요. 더 궁금한 점은 비슷한 경험을 가진 선배에게 직접 물어볼 수 있어요."
)

# 이번 답에 쓰지 않은 글이 검색에 더 걸렸을 때만 시스템이 맺음말 뒤에 붙인다 (모델이 쓰지 않는다)
MORE_STORIES_HINT = "다른 선배 이야기도 더 있어요."

# 검색·Claude 호출이 실패했을 때. answer_type 은 no_evidence 로 보내서 프론트가 멘토 찾기로 이어 준다.
# (새 오류 코드를 만들지 않아 프론트를 고칠 필요가 없다)
TEMPORARY_ERROR_MESSAGE = (
    "지금은 자료를 찾는 데 잠깐 문제가 생겼어요. 잠시 후 다시 물어봐 주세요. "
    "그동안 비슷한 경험을 가진 선배를 찾아볼 수도 있어요."
)


def looks_like_crisis(question: str) -> bool:
    """
    위기 신호가 있는지. 판정은 이 함수 하나로만 한다 (RAG 파이프라인도 이 함수를 쓴다).
    main.py 가 호출 횟수 제한보다 먼저 부른다 (막힌 학생도 안내를 받도록).
    """
    return _CRISIS_REGEX.search(question) is not None


def safety_answer(notice_shown: bool = False) -> AskResponse:
    """위기 신호일 때의 고정 안내 답변. notice_shown: 이 대화에서 위기 안내를 이미 한 번 보여 줬는지 (그러면 짧게)."""
    answer = _special_answer("safety", safety_message(notice_shown))
    answer.safety_notice = True
    answer.crisis_notice = True
    return answer


def _special_answer(answer_type: AnswerType, message: str) -> AskResponse:
    """출처 없는 안내 답변. no_evidence 만 has_enough_evidence=false (위 '하위 호환 규칙')."""
    return AskResponse(
        answer=message,
        sources=[],
        has_enough_evidence=answer_type != "no_evidence",
        answer_type=answer_type,
    )


# 실제 RAG 파이프라인 (한 번만 만든다. 서버가 뜰 때 warm_up_rag_pipeline 이 미리 만들고, 못 만들었으면 첫 질문 때 만든다)
_pipeline = None
# 만드는 동안 다른 요청이 또 만들지 않게 하는 잠금. 미리 만드는 중에 첫 질문이 오면 그 질문은 끝나기를 기다렸다가 같은 것을 쓴다
_pipeline_lock = threading.Lock()


def get_rag_pipeline():
    """
    RAG 파이프라인을 돌려준다. RAG_ENABLED=false 면 None (demo 답변을 쓴다).
    만들다 실패하면(패키지 미설치, API 키 없음 등) 오류를 그대로 낸다 → make_answer 가 안내 문구로 바꾼다.
    """
    global _pipeline
    if not config.RAG_ENABLED:
        return None
    if _pipeline is None:
        with _pipeline_lock:
            if _pipeline is None:  # 기다리는 사이에 다른 쪽이 이미 만들었을 수 있다
                # 여기서 import 한다: app.rag.messages 가 이 파일을 import 하므로, 파일 맨 위에서 하면 서로 물고 물린다
                from app.rag.pipeline import build_pipeline_from_env

                _pipeline = build_pipeline_from_env(local_chunks_path=config.RAG_LOCAL_CHUNKS)
    return _pipeline


def warm_up_rag_pipeline() -> bool:
    """
    RAG 파이프라인을 미리 만들어 둔다. 만들었으면(또는 이미 있으면) True.

    왜: 파이프라인을 만들 때 OpenAI·Anthropic·Supabase 패키지를 처음 읽어 들이는데, 작은 서버에서는 이게 오래 걸린다.
        첫 질문이 올 때 만들면 그 학생만 그만큼 더 기다린다 (질문 기록에서 배포·재시작 뒤 첫 질문이 약 20초 더 걸렸다).
    - RAG_ENABLED=false 면 아무것도 하지 않는다 (demo).
    - 실패해도 서버는 그대로 뜬다. 오류 종류만 로그에 남기고, 첫 질문 때 get_rag_pipeline 이 다시 시도한다.
    - 만들기만 한다. 유료 API·DB 를 부르지 않는다.
    """
    if not config.RAG_ENABLED:
        return False
    started = time.perf_counter()
    try:
        get_rag_pipeline()
    except Exception as err:
        logger.warning("RAG 파이프라인을 미리 만들지 못했어요 (첫 질문 때 다시 시도): %s", type(err).__name__)
        return False
    logger.info("RAG 파이프라인 준비 끝 (%.1f초)", time.perf_counter() - started)
    return True


def start_rag_warm_up() -> threading.Thread:
    """서버가 뜰 때 부른다 (main.py lifespan). 따로 도는 스레드에서 미리 만들어서 서버가 뜨는 것을 막지 않는다."""
    thread = threading.Thread(target=warm_up_rag_pipeline, name="rag-warm-up", daemon=True)
    thread.start()
    return thread


def _rag_answer(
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
) -> tuple[AskResponse, AnswerTrace]:
    from app.rag.adapter import to_ask_response

    try:
        pipeline = get_rag_pipeline()
    except Exception as err:
        logger.exception("RAG 파이프라인을 만들지 못했어요 (requirements-rag.txt 설치, API 키를 확인하세요)")
        answer = _special_answer("no_evidence", TEMPORARY_ERROR_MESSAGE)
        answer.temporary_error = True  # '자료가 없다'가 아니라 '잠깐 문제가 생겼다'로 화면에 보이게 한다
        return answer, AnswerTrace(
            route="error", fixed_reply="temporary_error", error_stage="build", error_type=error_name(err)
        )
    # pipeline.answer 는 스스로 오류를 처리한다
    result = pipeline.answer(
        question,
        previous_question=previous_question,
        previous_answer=previous_answer,
        seen_source_ids=seen_source_ids,
        safety_notice_shown=safety_notice_shown,
        crisis_notice_shown=crisis_notice_shown,
        more_hint_shown=more_hint_shown,
        previous_source_ids=previous_source_ids,
        previous_source_labels=previous_source_labels,
        senior_labels=senior_labels,
        seen_chunk_ids=seen_chunk_ids,
        progress=progress,
    )
    return to_ask_response(result), result.trace or AnswerTrace()


def make_answer(
    question: str,
    previous_question: str | None = None,
    previous_answer: str | None = None,
    seen_source_ids: list[str] | None = None,
    safety_notice_shown: bool = False,
    crisis_notice_shown: bool = False,
    more_hint_shown: bool = False,
    previous_source_ids: list[str] | None = None,
    previous_source_labels: list[str] | None = None,
) -> AskResponse:
    """answer_with_trace 의 답변만 (처리 과정이 필요 없는 곳에서 쓴다)."""
    return answer_with_trace(
        question,
        previous_question,
        previous_answer,
        seen_source_ids,
        safety_notice_shown,
        crisis_notice_shown,
        more_hint_shown,
        previous_source_ids,
        previous_source_labels=previous_source_labels,
        senior_labels=senior_labels,
        seen_chunk_ids=seen_chunk_ids,
    )[0]


def answer_with_trace(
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
) -> tuple[AskResponse, AnswerTrace]:
    """
    질문을 받아 (답변, 처리 과정)을 돌려준다. 처리 과정(AnswerTrace)은 질문 기록(app/asklog)에만 쓴다.
    previous_question·previous_answer: 같은 대화의 바로 앞 질문과 그 답 (없으면 None).
    이어지는 질문을 이해하고 같은 답을 되풀이하지 않는 데만 쓴다. 이 값들은 따로 저장하지 않는다
    (질문과 답변 자체는 main.py 의 /ask 가 이름 없이 ask_logs 에 저장한다).
    seen_source_ids: 이 대화에서 이미 보여 준 글 번호. "다른 선배 얘기도 들려줘"일 때 그 글을 빼고 찾는다.
    previous_source_ids·previous_source_labels: 바로 앞 답변에 쓴 글 번호와 그 글의 선배 라벨 ("선배 A").
      "선배 C는 대학에 갔어?"처럼 앞 답변의 선배를 가리켰을 때 그 선배의 글로 답하는 데 쓴다. 저장하지 않는다.
    senior_labels: 이 대화에서 글마다 보여 준 선배 라벨 [(글 번호, "선배 C")]. 같은 글에 같은 라벨을 다시 붙이는 데 쓴다. 저장하지 않는다.
    seen_chunk_ids: 이 대화의 앞 답변들이 근거로 삼은 조각 번호. 같은 문장을 되풀이하지 않는 데 쓴다. 저장하지 않는다.
    progress: 진행 단계를 받을 함수 (/ask/stream 이 쓴다). 실제 RAG 일 때만 불린다 (app/rag/pipeline.py RagPipeline.answer).
    """

    if looks_like_crisis(question):  # 위기 신호는 횟수 제한·RAG 보다 먼저 (main.py 는 이 경우 횟수 제한을 건너뛴다)
        trace = AnswerTrace(
            route="crisis_regex", emotional_state="T0", fixed_reply="safety_short" if crisis_notice_shown else "safety"
        )
        return safety_answer(crisis_notice_shown), trace

    # 위기 안내 바로 뒤의 짧은 말: RAG·demo 와 상관없이 같은 문구로 받는다 (AI 호출 없음, 민감 기록)
    if is_crisis_followup(question, previous_answer):
        trace = AnswerTrace(route="crisis_followup", emotional_state="T0", fixed_reply="crisis_followup")
        return _special_answer("off_topic", CRISIS_FOLLOWUP_MESSAGE), trace

    if config.RAG_ENABLED:
        return _rag_answer(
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

    # ---- 아래는 demo 답변 ----
    # 인사만 온 경우: demo 에서도 꾸로록 소개로 답한다 (LLM 없이 빠른 경로만. 자세한 건 app/rag/intent.py)
    greeting = fast_path_intent(question)
    if greeting is not None:
        # 작별·감사·웃음·안부는 kind 별 문구, 그 밖의 인사는 꾸로록 소개 (app/rag/intent.py fixed_reply_for)
        intro = AskResponse(
            answer=template_for(greeting) or INTRO_MESSAGE,
            sources=[], has_enough_evidence=True, answer_type="off_topic", intent="greeting",
        )
        return intro, AnswerTrace(route="demo", fixed_reply="greeting")

    if any(word in question for word in OFF_TOPIC_KEYWORDS):
        return _special_answer("off_topic", OFF_TOPIC_MESSAGE), AnswerTrace(route="demo", fixed_reply="off_topic")

    if any(word in question for word in NO_EVIDENCE_KEYWORDS):
        return _special_answer("no_evidence", NO_EVIDENCE_MESSAGE), AnswerTrace(route="demo", fixed_reply="no_evidence")

    demo = AskResponse(
        answer=(
            "[demo 답변] 대학을 바로 가지 않은 선배들은 '내가 무엇을 하고 싶은지 직접 확인해 보고 싶어서'라고 "
            "많이 이야기했어요. 일을 해 본 뒤 배우고 싶은 것이 분명해져 진학을 다시 고민한 경우도 있었어요. "
            "(아직 실제 인터뷰 데이터가 연결되지 않은 예시 답변입니다)"
        ),
        sources=DEMO_SOURCES,
        has_enough_evidence=True,
        answer_type="answer",
    )
    return demo, AnswerTrace(route="demo", fixed_reply="demo_answer")
