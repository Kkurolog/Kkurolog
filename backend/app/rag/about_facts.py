"""
꾸로록 설명(about_service) 사실표. 생성 답(about_writer.py)은 여기 있는 문장만 쓸 수 있다.
계획: docs/proposals/about-generation-plan.md (D안) · 사실 조사: docs/proposals/about-facts-draft.md

규칙
- 한 문장에 사실 하나. 학생에게 보일 해요체로 쓴다.
- 기능을 바꾼 사람이 같은 PR 에서 이 표를 고친다. 코드로 확인할 수 있는 사실은 check 에
  "이 파일에 이 글자가 있어야 한다"를 적는다. tests/test_about_facts.py 가 확인한다 (어긋나면 테스트가 실패한다).
- 확인할 수 없거나 틀린 것으로 판정된 문장은 넣지 않는다 (사실표 초안의 F25·F30·F34 는 뺐다).
- 운영 설정(.env)에 기대는 사실은 note 에 적는다. 테스트로는 운영 값을 확인할 수 없다.
"""

from dataclasses import dataclass

# 분류 (사실표 초안 2~4절)
CAN = "할 수 있는 것"
CANNOT = "할 수 없는 것"
FEATURE = "기능"
USAGE = "사용법"
SOURCE = "데이터 출처"


@dataclass(frozen=True)
class Fact:
    id: str
    text: str
    category: str
    check: tuple[str, str] | None = None  # (저장소 기준 파일 경로, 그 파일에 있어야 하는 글자)
    note: str = ""


FACTS: list[Fact] = [
    Fact("F01", "꾸로록은 거꾸로캠퍼스 졸업생 선배들의 인터뷰를 바탕으로 답하는 챗봇이에요.", SOURCE, ("docs/CONTEXT.md", "인터뷰")),
    Fact("F02", "답변은 AI가 선배들의 글을 읽고 정리해서 써요. 사람이 직접 쓰지 않아요.", FEATURE, ("backend/app/rag/pipeline.py", "self.generator.generate(")),
    Fact("F03", "지금 고민과 닮은 선배 이야기를 찾아 드려요.", CAN, ("backend/app/rag/pipeline.py", "def retrieve(")),
    Fact("F04", "선배가 왜 그 길을 골랐는지, 어떤 시행착오가 있었는지 출처와 함께 전해요.", CAN, ("frontend/src/components/AnswerCards.tsx", "원문 보기")),
    Fact(
        "F05",
        "자료가 부족하면 비슷한 경험을 가진 선배(멘토)에게 첫 연락을 꾸로록이 대신 전해요.",
        CAN,
        ("backend/app/mail/contact_flow.py", "멘토에게 메일"),
        note="운영에서 메일이 실제로 나가는지(MAIL_ENABLED)는 테스트로 확인할 수 없다",
    ),
    Fact("F06", "합격 점수나 등급 같은 공식 숫자는 알려 드리지 않아요.", CANNOT, ("backend/app/rag/intent.py", '"realtime": f"바뀌는 정보는')),
    Fact("F07", "선배들의 글에 없는 내용은 지어내지 않아요.", CANNOT, ("backend/app/rag/generator.py", "지어내")),
    Fact("F08", "과제를 대신 하거나 진로와 관계없는 질문에는 답하지 않아요.", CANNOT, ("backend/app/rag/intent.py", "def oos_reply")),
    Fact("F11", "찾은 글에 없으면 \"현재 자료만으로는 답하기 어려워요\"라고 말해요.", FEATURE, ("backend/app/services/answer.py", "현재 자료만으로는 답하기 어려워요")),
    Fact(
        "F45",
        "첫 화면의 노란 꾸로록을 누를 때마다 추천 질문을 입력창에 하나씩 써 줘요. 보내기는 직접 눌러요.",
        USAGE,
        ("frontend/src/app/(student)/page.tsx", "const SUGGESTED_QUESTIONS"),
    ),
    Fact(
        "F46",
        "첫 화면 오른쪽 아래의 접힌 종이 귀퉁이를 넘기거나 누르면 사용 가이드가 나와요.",
        USAGE,
        ("frontend/src/components/GuidePage.tsx", "종이를 넘겨 꾸로록 사용 가이드 보기"),
    ),
    Fact(
        "F47",
        "선배 이야기 답의 각 카드 아래에 출처가 있고, 원문이 공개된 글은 '원문 보기'로 원래 글을 열 수 있어요.",
        FEATURE,
        ("frontend/src/components/AnswerCards.tsx", "원문 보기"),
    ),
    Fact(
        "F51",
        "진로와 관계없는 질문에는 무엇을 물었는지 짚고, 왜 답하지 않는지만 말해요.",
        CANNOT,
        ("backend/app/rag/intent.py", "def oos_reply"),
    ),
    Fact(
        "F52",
        "선배 이야기 답 아래에 좋아요·싫어요가 있고, 누가 눌렀는지는 남지 않아요.",
        USAGE,
        ("frontend/src/components/AnswerFeedback.tsx", 'message.answerType === "answer" || message.answerType === "no_evidence"'),
    ),
    Fact(
        "F54",
        "한 사람이 하루에 물을 수 있는 질문 수에 한도가 있어요.",
        CANNOT,
        ("backend/app/config.py", "RATE_LIMIT_CLIENT_PER_DAY"),
        note="운영 한도 값은 .env 로 바뀔 수 있다 (숫자는 말하지 않는다)",
    ),
    Fact(
        "F57",
        "\"더 자세히\", \"그 선배는 왜 그랬어?\"처럼 이어서 물을 수 있어요.",
        USAGE,
        ("backend/app/rag/pipeline.py", "standalone_question"),
    ),
    Fact("F58", "선배 이야기 답 맨 위에 몇 개의 이야기를 찾았는지 보여 줘요.", FEATURE, ("backend/app/rag/cards.py", "def result_line_for")),
    Fact(
        "F59",
        "왼쪽 메뉴의 '멘토 찾아보기'에서 연락할 수 있는 선배(멘토)를 직접 둘러볼 수 있어요.",
        USAGE,
        ("frontend/src/app/(student)/mentors/page.tsx", "멘토 찾아보기"),
    ),
]

FACT_BY_ID: dict[str, Fact] = {f.id: f for f in FACTS}

# 측면(aspect)마다 생성에 넘길 사실. 지금은 what(꾸로록 소개)만 생성한다 (계획 7절 2단계)
ASPECT_FACTS: dict[str, list[str]] = {
    "what": [f.id for f in FACTS if f.category in (SOURCE, FEATURE, CAN, CANNOT, USAGE)],
}

# 생성에 실패하거나 검사에서 다 지워졌을 때의 대체 답 (순서대로 잇는다): 소개 + 할 수 있는 것 2 + 할 수 없는 것 2
FALLBACK_FACTS: dict[str, list[str]] = {
    "what": ["F01", "F03", "F04", "F07", "F08"],
}

# 사실표에 없는 것을 물었을 때: 고정 한 줄 + 관련 사실 (모델이 못 고르면 이 두 개)
UNKNOWN_LINE = "그건 꾸로록이 확인해 드릴 수 없는 내용이에요."
UNKNOWN_DEFAULT_FACTS: dict[str, list[str]] = {
    "what": ["F01", "F46"],
}

# 사실 글에 없어도 써도 되는 이름 (검사 4)
ALLOWED_NAMES = {"꾸로록", "거꾸로캠퍼스", "거캠", "AI"}
