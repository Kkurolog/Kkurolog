"""
질문 속 '포함할 조건'과 '제외할 조건'을 규칙으로 나눈다 (AI 호출 없음).

왜 필요한가 (2026-11-30 실제 테스트에서 틀린 예)
  - "돈이 없어서 대학 못 간 선배는?"  → '대학'이라는 낱말 때문에 대학에 간 멘토를 추천했다
  - "취업 안 하고 대학 간 선배"       → '취업' 멘토를 추천했다
  - "자기개발 어떻게 했어?"           → '개발'을 IT 개발로 보고 소프트웨어 개발 이야기·멘토를 냈다
  낱말이 들어 있는지만 보면 "안 / 못 / 말고 / 대신 / 없이" 같은 부정 표현을 놓친다.

누가 쓰나
  - 멘토 추천 (app/services/mentors.py): 프론트가 /ask 와 동시에 질문 글만 보내므로, 의도 분석(AI)을 기다리지 않고 이 규칙으로 나눈다
  - 검색·답변 (app/rag/pipeline.py, intent.apply_conditions): 의도 분석 결과에 이 규칙의 제외 조건을 더한다 (AI 가 놓쳐도 걸러지게)

규칙
  1. 동음이의어를 먼저 가린다: "자기개발", "개발도상국", "지역 개발" 의 '개발'은 IT 개발이 아니다 (NON_IT_DEV_*)
  2. 길·분야를 뜻하는 낱말(TERMS)을 찾는다. 낱말 바로 뒤에 부정 표현이 오면 제외, 아니면 포함
       "대학 못 간", "취업 안 하고", "대학 말고", "창업 대신", "유학 없이", "대학이 아닌", "대학에 가지 않고"
  3. 같은 태그가 양쪽에 다 나오면 제외가 이긴다
  4. '실패'는 제외가 아니다: "대학에 못 붙어서", "떨어져서", "불합격" 은 그 길을 가려던 사람이라 '찾는 길'로 둔다
     ("대학에 못 붙어서 재수한 선배" → 대학을 찾는다). "대학 못 간" 은 그대로 제외다
  ⚠️ 낱말·부정 표현 목록을 바꾸면 tests/test_conditions.py 를 꼭 돌린다. 태그 code 는 docs/TAGS.md 를 따른다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# 1. 동음이의어: IT 개발이 아닌 '개발'
# ---------------------------------------------------------------------------
# 앞에 붙는 말 + 개발. 두 글자 이상이면 띄어 써도 같은 말로 본다 ("자기 개발")
NON_IT_DEV_PREFIXES = [
    "자기", "자아", "능력", "역량", "인재", "인적자원", "지역", "도시", "국토", "부동산", "신약",
    "국제", "교재", "교육과정", "커리큘럼", "메뉴", "레시피", "상권", "관광",
]
# 개발 + 뒤에 붙는 말
NON_IT_DEV_SUFFIXES = ["도상", "제한", "협력", "새발"]

_NON_IT_DEV = re.compile(
    "|".join(
        [rf"{p}\s*개발(?!자)" for p in NON_IT_DEV_PREFIXES]  # '지역 개발자 모임'의 개발자는 IT 개발자일 수 있어 뺀다
        + [r"(?<![가-힣])재개발"]  # '현재 개발 중' 은 아니다
        + [rf"개발\s*{s}" for s in NON_IT_DEV_SUFFIXES]
    )
)
_MASK = "□□"  # 가린 '개발' 자리. 어떤 낱말과도 겹치지 않는다

# 흔한 맞춤법 실수를 바로잡아 검색한다 (임베딩이 '개발'에 끌려가지 않게). 학생에게 보이는 글은 바꾸지 않는다
_SPELLING = [(re.compile(r"자기\s*개발"), "자기계발"), (re.compile(r"자아\s*개발"), "자아계발")]

# 가린 뒤에도 이런 말이 남아 있으면 IT 이야기다
IT_WORDS = ["개발", "코딩", "코더", "프로그래밍", "프로그래머", "소프트웨어", "앱", "웹", "컴퓨터", "인공지능", "AI", "IT"]


def mask_non_it_dev(text: str) -> str:
    """IT 개발이 아닌 '개발'을 가린다. 예: "자기개발 어떻게 했어?" → "자기□□ 어떻게 했어?" (글자 수는 같다)"""
    return _NON_IT_DEV.sub(lambda m: m.group(0).replace("개발", _MASK), text)


def normalize_for_search(text: str) -> str:
    """검색(임베딩)에 넣을 질문. '자기개발' → '자기계발' 처럼 흔한 맞춤법 실수만 고친다."""
    for pattern, fixed in _SPELLING:
        text = pattern.sub(fixed, text)
    return text


def only_non_it_dev(text: str) -> bool:
    """'개발'이 동음이의어로만 쓰였는지 ("자기개발 어떻게 했어?" → True, "자기개발로 코딩 배웠어" → False)."""
    return mask_non_it_dev(text) != text and not has_it_word(text)


def has_it_word(text: str) -> bool:
    """동음이의어를 가린 뒤에도 IT 를 뜻하는 말이 남아 있는지."""
    masked = mask_non_it_dev(text)
    return any(w in masked for w in IT_WORDS)


# ---------------------------------------------------------------------------
# 2. 길·분야 낱말 → 태그 code (docs/TAGS.md)
# ---------------------------------------------------------------------------
UNIVERSITY = ("domestic_university", "overseas_university", "alternative_university")

# (낱말, 경로 code, 분야 code). 긴 낱말을 먼저 찾는다 ("해외 대학" 이 "대학" 보다 먼저)
TERMS: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = [
    ("해외 대학", ("overseas_university",), ()),
    ("유학", ("overseas_university",), ()),
    ("국내 대학", ("domestic_university",), ()),
    ("대안 대학", ("alternative_university",), ()),
    ("대학교", UNIVERSITY, ()),
    ("대학", UNIVERSITY, ()),
    ("진학", UNIVERSITY, ()),
    ("대입", UNIVERSITY, ()),
    ("검정고시", ("exam_prep",), ()),
    ("수능", ("exam_prep",), ()),
    ("입시", ("exam_prep",), ()),
    ("취업", ("employment",), ()),
    ("취직", ("employment",), ()),
    ("회사", ("employment",), ()),
    ("직장", ("employment",), ()),
    ("인턴십", ("internship",), ()),
    ("인턴", ("internship",), ()),
    ("창업", ("startup",), ()),
    ("스타트업", ("startup",), ()),
    ("프리랜서", ("freelance",), ()),
    ("갭이어", ("gap_year",), ()),
    ("군 복무", ("military_service",), ()),
    ("군대", ("military_service",), ()),
    ("입대", ("military_service",), ()),
    ("부트캠프", ("training_program",), ()),
    ("개발", (), ("dev_it",)),
    ("코딩", (), ("dev_it",)),
    ("프로그래밍", (), ("dev_it",)),
    ("디자인", (), ("design_art",)),
    ("미술", (), ("design_art",)),
    ("예술", (), ("design_art",)),
    ("음악", (), ("design_art",)),
    ("영상", (), ("media_content",)),
]
_TERM_INFO = {term.replace(" ", ""): (paths, fields) for term, paths, fields in TERMS}
_TERM_RE = re.compile(
    "|".join(r"\s*".join(map(re.escape, term.split())) for term, _, _ in sorted(TERMS, key=lambda t: -len(t[0])))
)

# 낱말 바로 뒤의 부정 표현. 순서: (조사) (진학·준비 같은 말) ('가는 거' 같은 말) 부정어
_NEGATION_TAIL = re.compile(
    r"""^
    (?:을|를|에|은|는|이|가|도|으로|로|에는|에도|까지|만)?
    (?:\s*(?:진학|입학|준비|지원|입대|도전|생활))?
    (?:\s*(?:가는|하는|다니는|간|한)\s*(?:거|것|게)\s*(?:은|도|이|보다)?)?
    \s*(?:
        (?:안|못(?!\s*붙))(?:\s+|(?=[하가갔간갈다했해되된돼들받]))   # '안 가고', '못 간', '안해'. '안에서'·'안내'는 아니다
      | 말고 | 대신 | 없이 | 빼고 | 제외 | 아닌 | 아니
      | [가-힣]{0,3}지\s*(?:않|못|말)                        # '가지 않고', '진학하지 않은', '하지 말고'
    )""",
    re.VERBOSE,
)
_TAIL_WINDOW = 16

# ---------------------------------------------------------------------------
# 'etc' 분야의 상세 값 (people.field_detail)
# ---------------------------------------------------------------------------
# 의학처럼 정식 태그가 없는 분야는 데이터에 etc + field_detail ["의학"] 으로 들어 있다 (docs/TAGS.md).
# 태그 검색은 정식 태그만 보고, 유사도 검색은 "의대"와 원문("의과대학", "의사")을 잘 잇지 못해서
# "의대 간 선배 있어?"에 해외 의대 선배(98627413)가 50등 안에도 들지 않았다 (2026-11-30 측정).
# 질문에 이 말이 있으면 그 상세 값을 가진 선배의 글을 태그가 맞는 선배처럼 먼저 고른다 (pipeline.detail_hits).
# 상세 값은 TAGS.md 의 표기와 같게 쓴다. 상세 값이 정식 태그로 승격되면 여기서 빼고 태그 쪽으로 옮긴다.
FIELD_DETAIL_TERMS: dict[str, re.Pattern] = {
    # '의사결정·의사소통·의사 표현'의 의사는 아니다
    "의학": re.compile(r"의대|의과대학|의학|의예과|의사(?!\s*(?:결정|소통|표현|전달))"),
}


def field_details_in(text: str) -> list[str]:
    """질문에 든 'etc 분야 상세 값'. 예: "의대 간 선배 있어?" → ["의학"]"""
    return [detail for detail, pattern in FIELD_DETAIL_TERMS.items() if pattern.search(text)]


# 멘토 추천에 넘기는 말(mentor_query)에서 '학생의 질문'과 '백엔드가 덧붙인 말'(답변 속 선배의 길, "국내 대학 제외")을 가르는 표시.
# 멘토 추천은 글 하나만 받으므로, 이 표시 앞만 '질문 속'이라고 말한다 (질문에 없는 말을 질문 속이라고 하지 않게).
# 학생이 직접 칠 일이 없는 글자를 쓴다.
MENTOR_QUERY_SEP = " ‖ "


def join_mentor_query(question: str, extra: list[str]) -> str:
    """학생의 질문 + 덧붙일 말. 덧붙일 말이 없으면 질문만."""
    extra = [w for w in extra if w]
    return f"{question.strip()}{MENTOR_QUERY_SEP}{' '.join(extra)}" if extra else question.strip()


def split_mentor_query(text: str) -> tuple[str, str]:
    """(학생의 질문, 덧붙인 말). 표시가 없으면 전부 질문이다."""
    question, _, extra = text.partition(MENTOR_QUERY_SEP.strip())
    return question.strip(), extra.strip()


@dataclass
class Conditions:
    """질문에서 나눈 조건. 태그는 docs/TAGS.md 의 영어 code."""

    include_paths: list[str] = field(default_factory=list)
    include_fields: list[str] = field(default_factory=list)
    exclude_paths: list[str] = field(default_factory=list)
    exclude_fields: list[str] = field(default_factory=list)
    # 질문 속 '제외' 표현 (예: "대학 못 간"). 멘토 추천 이유에 쓴다
    excluded_phrases: list[str] = field(default_factory=list)
    # 동음이의어를 가리고 제외 표현을 지운 질문. 멘토 추천의 낱말 비교에 쓴다 (제외한 낱말로 점수를 주지 않게)
    positive_text: str = ""

    @property
    def excluded(self) -> set[str]:
        return {*self.exclude_paths, *self.exclude_fields}

    @property
    def included(self) -> set[str]:
        return {*self.include_paths, *self.include_fields}


def _add(target: list[str], codes: tuple[str, ...]) -> None:
    for c in codes:
        if c not in target:
            target.append(c)


# "자동차 말고", "요리 분야 빼고": 태그 목록에 없는 주제도 학생이 빼 달라고 한 낱말로 잡는다
_PUT_ASIDE = re.compile(r"([가-힣A-Za-z0-9]{2,12})(?:\s*(?:분야|쪽|관련|계열|전공))?\s*(?:말고|빼고|제외하고)")
# 주제가 아니라 앞 내용을 가리키는 말 ("그거 말고", "그 선배 말고")
_NOT_A_TOPIC = {"그거", "이거", "저거", "그것", "이것", "그건", "이건", "그런거", "이런거", "선배", "사람", "이야기", "얘기", "그분", "이분", "방금", "아까"}
PUT_ASIDE_MAX = 3


def put_aside_words(text: str) -> list[str]:
    """학생이 "~말고 / ~빼고 / ~제외하고"로 빼 달라고 한 낱말. 예: "자동차 말고 그냥 휴학한 선배" → ["자동차"]"""
    words = [m.group(1) for m in _PUT_ASIDE.finditer(text) if m.group(1) not in _NOT_A_TOPIC]
    return list(dict.fromkeys(words))[:PUT_ASIDE_MAX]


def parse_conditions(text: str) -> Conditions:
    """
    질문(또는 멘토 키워드)을 포함 조건과 제외 조건으로 나눈다.
    예: "취업 안 하고 대학 간 선배" → 포함 [국내·해외·대안 대학], 제외 [employment]
        "대학 안 가기" (멘토 키워드) → 제외 [국내·해외·대안 대학]
    """
    masked = mask_non_it_dev(text)
    cond = Conditions()
    positive = list(masked)
    last_end = 0  # 바로 앞 제외 표현이 끝난 곳 ("대학에 진학하지 않은" 의 '진학'을 한 번 더 세지 않게)
    for m in _TERM_RE.finditer(masked):
        paths, fields = _TERM_INFO[re.sub(r"\s+", "", m.group(0))]
        if m.start() < last_end:  # 앞 제외 표현 안에 든 낱말 → 같이 제외
            _add(cond.exclude_paths, paths)
            _add(cond.exclude_fields, fields)
            continue
        tail = _NEGATION_TAIL.match(masked[m.end() : m.end() + _TAIL_WINDOW])
        if tail:
            _add(cond.exclude_paths, paths)
            _add(cond.exclude_fields, fields)
            end = m.end() + tail.end()
            while end < len(masked) and "가" <= masked[end] <= "힣":  # 낱말 끝까지 ("대학 못" → "대학 못 간")
                end += 1
            cond.excluded_phrases.append(masked[m.start() : end].strip())
            positive[m.start() : end] = " " * (end - m.start())
            last_end = end
        else:
            _add(cond.include_paths, paths)
            _add(cond.include_fields, fields)
    cond.include_paths = [c for c in cond.include_paths if c not in cond.exclude_paths]  # 제외가 이긴다
    cond.include_fields = [c for c in cond.include_fields if c not in cond.exclude_fields]
    cond.positive_text = "".join(positive)
    return cond
