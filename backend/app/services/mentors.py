"""
멘토 데이터를 읽고 다루는 곳.

- MAIL_ENABLED=true: Supabase 의 mentors 테이블을 읽는다 (supabase/migrations/0002_mail_tables.sql).
  관리자 페이지에서 고친 내용이 바로 반영된다 (고치면 admin/router.py 가 clear_cache() 를 부른다).
  학생 화면의 목록·추천만 LIST_CACHE_SECONDS 동안 저장해 두고 다시 쓴다 (Supabase 가 한 번에 0.5~1.5초 걸려
  멘토 화면·온보딩 투어가 느렸다). 문의를 보낼 때(get_mentor·get_mentor_email)는 항상 새로 읽는다.
- 꺼져 있으면(기본): 가짜(demo) 멘토가 담긴 JSON 파일(app/data/mentors_demo.json)을 읽는다.
두 경우 모두 같은 모양(dict)으로 바꿔서 아래 함수들은 그대로 쓴다.

중요한 규칙 (docs/DATA.md):
  - 멘토 참여에 동의(consent=true)한 졸업생만 밖으로 내보낸다.
  - 이메일 같은 연락처는 학생에게 보여주지 않는다. (schemas.Mentor 에 email 필드가 없다)
"""

import json
import logging
import time
from pathlib import Path

from fastapi import HTTPException

from app.avatars import avatar_id_for_key
from app.mail import store as mail_store
from app.mail.config import MailNotConfigured, mail_enabled
from app.rag.conditions import MENTOR_QUERY_SEP, UNIVERSITY, Conditions, parse_conditions, split_mentor_query

ANY_UNIVERSITY = "any_university"  # 멘토 키워드가 어느 대학인지 말하지 않을 때 (아래 _mentor_conditions)
from app.schemas import Mentor, MentorRecommendation, RecommendedMentor, RecommendResponse

logger = logging.getLogger("uvicorn.error")

MAX_RECOMMENDATIONS = 3
MAX_MATCHED_TAGS = 2  # 추천 카드에 보이는 '맞은 경험 태그' 수
FALLBACK_REASON = "딱 맞는 경험을 적어 둔 선배는 아직 없지만, 편하게 물어봐도 괜찮아요"

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "mentors_demo.json"


# Supabase mentors 테이블의 칸 → 이 파일이 쓰는 이름 (JSON 과 같음)
_DB_FIELDS = ("id", "name", "exit_year", "career_paths", "path_summary", "summary", "tags", "topics",
              "consent", "available", "email", "person_id", "status_short")


def _from_db(row: dict) -> dict | None:
    """DB 한 줄을 JSON 과 같은 모양으로. 화면에 꼭 필요한 값(엑시트 연도)이 비어 있으면 건너뛴다."""
    mentor = {field: row.get(field) for field in _DB_FIELDS}
    mentor["created_at"] = row.get("created_at") or ""  # 목록 순서용 (학생용 응답에는 나가지 않는다: Mentor 에 없는 칸)
    if mentor["exit_year"] is None:
        logger.warning("mentors 테이블의 %s 에 exit_year 가 없어 목록에서 뺌", mentor["id"])
        return None
    return mentor


def _load_all_mentors() -> list[dict]:
    """멘토를 전부 읽는다. (동의하지 않은 멘토, 이메일 포함 = 내부 전용)"""
    if mail_enabled():
        try:
            rows = mail_store.get_store().list_mentors()
        except (mail_store.StoreError, MailNotConfigured) as err:
            logger.error("멘토 목록 읽기 실패: %s", err)
            raise HTTPException(status_code=502, detail="멘토 정보를 불러오지 못했어요. 잠시 후 다시 시도해 주세요.") from None
        mentors = [m for m in (_from_db(row) for row in rows) if m is not None]
        # 학생 화면 순서: 최근에 추가한 멘토가 위 (같으면 ID 순). 고친 시각이 아니라 추가한 시각이라, 정보를 고쳐도 순서가 바뀌지 않는다
        mentors.sort(key=lambda m: m["id"])
        mentors.sort(key=lambda m: m["created_at"], reverse=True)
        return _with_statuses(mentors)
    with DATA_FILE.open(encoding="utf-8") as f:
        return json.load(f)


def _with_statuses(mentors: list[dict]) -> list[dict]:
    """멘토마다 학생 화면 소개 줄에 보일 근황을 정한다.
    1. 멘토에 직접 적은 근황(mentors.status_short, 관리자 멘토 수정 창)이 있으면 그 값
    2. 없으면 연결한 인터뷰 인물의 가장 최근 인터뷰 당시 근황 (선배 카드의 근황과 같은 값)
    3. 둘 다 없으면 빈 값 → 화면은 경로 요약을 보여 준다
    인터뷰 근황을 읽지 못해도(표가 아직 없음 등) 멘토 목록을 막지 않는다."""
    person_ids = sorted({m["person_id"] for m in mentors if m.get("person_id")})
    statuses: dict[str, tuple[str, int | None]] = {}
    if person_ids:
        try:
            statuses = mail_store.get_store().latest_interview_statuses(person_ids)
        except Exception as err:
            logger.warning("멘토 근황(인터뷰)을 읽지 못함: %s", type(err).__name__)
    for m in mentors:
        own = (m.get("status_short") or "").strip()
        linked, year = statuses.get(m.get("person_id") or "", ("", None))
        if own:  # 멘토에 직접 적은 근황이 먼저다 (관리자 멘토 수정 창에서 고친 값 = 연락받는 지금의 모습). 인터뷰가 아니라 해는 없다
            m["status_short"], m["status_year"] = own, None
        else:  # 비어 있으면 연결한 인물의 가장 최근 인터뷰 근황 (선배 카드와 같은 말 + 인터뷰한 해)
            m["status_short"], m["status_year"] = linked, year if linked else None
    return mentors


# 학생 화면의 목록·추천용 저장 (Supabase 를 쓸 때만). 관리자 페이지 밖에서 DB 를 직접 고치면 최대 이 시간만큼 늦게 보인다
LIST_CACHE_SECONDS = 60.0
_list_cache: tuple[float, list[dict]] | None = None  # (읽은 시각, 전체 멘토)


def clear_cache() -> None:
    """저장해 둔 목록을 버린다. 관리자 페이지에서 멘토를 추가·수정·삭제하면 부른다 (테스트도 매번 부른다)."""
    global _list_cache
    _list_cache = None


def _load_for_listing() -> list[dict]:
    """학생 화면의 목록·추천용. Supabase 면 잠깐 저장해 둔 것을 쓴다 (demo JSON 은 빨라서 저장하지 않는다)."""
    global _list_cache
    if not mail_enabled():
        return _load_all_mentors()
    now = time.monotonic()
    if _list_cache is not None and now - _list_cache[0] < LIST_CACHE_SECONDS:
        return _list_cache[1]
    mentors = _load_all_mentors()  # 실패하면 502 를 올리고 저장하지 않는다
    _list_cache = (now, mentors)
    return mentors


def _consented_mentors(cached: bool = False) -> list[dict]:
    """참여에 동의한 멘토만 남긴다. 밖으로 나가는 모든 멘토는 이 함수를 거친다."""
    mentors = _load_for_listing() if cached else _load_all_mentors()
    return [m for m in mentors if m.get("consent") is True]


def _to_public(raw: dict) -> Mentor:
    """내부 데이터를 공개용 형태로 바꾼다. Mentor 에 없는 필드(email, person_id 등)는 버려진다."""
    # 아바타: 인터뷰 인물과 연결된 멘토면 person_id 로 정한다 → 답변 카드에 나온 같은 선배와 같은 그림
    avatar_id = avatar_id_for_key(raw.get("person_id") or raw["id"])
    return Mentor.model_validate({**raw, "avatar_id": avatar_id})


# 팀원 계정으로 만든 멘토 (서비스를 만든 팀원. 졸업생 멘토가 먼저 보이도록 목록 맨 아래에 둔다)
TEAM_MENTOR_IDS = frozenset({"mt-01", "mt-02", "mt-03", "mt-04", "mt-05", "mt-06"})


def _listing_rank(mentor: dict) -> int:
    """멘토 찾아보기 순서: 0 = 연락 가능한 졸업생 멘토, 1 = 지금 연락을 받지 않는 멘토, 2 = 팀원 멘토(연락 가능 여부와 상관없이)."""
    if mentor["id"] in TEAM_MENTOR_IDS:
        return 2
    return 0 if mentor.get("available") else 1


def list_mentors() -> list[Mentor]:
    """학생에게 보여줄 멘토 목록 (동의한 멘토만).
    연락 가능한 멘토가 위, 연락을 받지 않는 멘토가 그 아래, 팀원 멘토는 맨 아래. 같은 묶음 안에서는 원래 순서(최근에 추가한 멘토가 위)."""
    mentors = sorted(_consented_mentors(cached=True), key=_listing_rank)
    return [_to_public(m) for m in mentors]


def get_mentor(mentor_id: str) -> Mentor | None:
    """ID로 멘토 한 명을 찾는다. 없거나 동의하지 않은 멘토면 None."""
    for m in _consented_mentors():
        if m["id"] == mentor_id:
            return _to_public(m)
    return None


def get_mentor_email(mentor_id: str) -> str | None:
    """
    멘토의 이메일 주소. **서버 안에서만** 쓴다 (나중에 실제 메일을 보낼 때).
    절대 API 응답에 넣지 않는다.
    """
    for m in _consented_mentors():
        if m["id"] == mentor_id:
            return m.get("email")
    return None


# ---------------------------------------------------------------------------
# 멘토 추천
# ---------------------------------------------------------------------------

# 너무 흔해서 매칭에 쓰면 엉뚱한 멘토가 나오는 단어 (demo 데이터 기준으로 고른 것)
STOP_WORDS = {"준비", "생활", "선택", "경험", "보내는", "다루기", "구하기", "공부"}


def _keywords(mentor: dict) -> list[str]:
    """멘토의 태그·답변 가능 주제·진로 경로를 매칭용 키워드로 모은다."""
    return mentor["tags"] + mentor["topics"] + mentor["career_paths"]


def _match(question: str, keyword: str) -> tuple[int, str] | None:
    """
    키워드가 질문과 겹치는지 보고 (점수, 질문 속에서 찾은 말)을 돌려준다. 안 겹치면 None.
    - 키워드 전체가 질문에 있으면 2점 (띄어쓰기 무시: '창업 후 진학' ↔ '창업후진학')
    - 아니면 키워드를 이루는 단어(2글자 이상) 중 하나라도 질문에 있으면 1점
      (예: '해외 대학' 의 '해외' ↔ 질문 '해외로 가고 싶어')
    """
    if keyword.replace(" ", "") in question.replace(" ", ""):
        return 2, keyword
    for word in keyword.replace("·", " ").split():
        if len(word) >= 2 and word not in STOP_WORDS and word in question:
            return 1, word
    return None


def _mentor_conditions(mentor: dict) -> tuple[set[str], set[str]]:
    """
    멘토 키워드 각각을 parse_conditions 로 읽어 (간 길·분야 태그, '가지 않은' 길·분야 태그) 를 모은다.
    예: '대학 진학', '해외 대학' → 간 길에 대학 / '대학 안 가기', '대학을 가지 않는 선택' → 가지 않은 길에 대학
    """
    went: set[str] = set()
    skipped: set[str] = set()
    for keyword in _keywords(mentor):
        cond = parse_conditions(keyword)
        included = cond.included
        if set(UNIVERSITY) <= included:
            # '대학 진학' 처럼 어느 대학인지 말하지 않았다 → '대학에 갔다'만 안다 (해외 대학을 뺀 질문에서 빠지면 안 된다)
            included = (included - set(UNIVERSITY)) | {ANY_UNIVERSITY}
        went |= included
        skipped |= cond.excluded
    return went, skipped


def _excluded_by(question_cond: Conditions, mentor: dict) -> bool:
    """질문이 제외한 길·분야를 이 멘토가 갔으면 True (추천하지 않는다). 예: "대학 못 간 선배" ↔ '대학 진학' 멘토"""
    went, _ = _mentor_conditions(mentor)
    excluded = question_cond.excluded
    if set(UNIVERSITY) <= excluded:  # 대학을 통째로 뺐다 ("대학 못 간") → 어느 대학이든 간 멘토는 뺀다
        excluded = excluded | {ANY_UNIVERSITY}
    return bool(excluded & went)


def _fallback(mentors: list[dict]) -> list[MentorRecommendation]:
    """매칭되는 멘토가 없을 때: 진로 경로가 서로 다른 멘토를 골라 보여준다."""
    picked: list[dict] = []
    seen_paths: set[str] = set()
    for m in mentors:
        if m["career_paths"][0] not in seen_paths:
            picked.append(m)
            seen_paths.add(m["career_paths"][0])
        if len(picked) == MAX_RECOMMENDATIONS:
            break
    return [
        # 질문과 맞은 경험이 없으니 태그도 보여 주지 않는다 (아무 태그나 보이면 질문과 상관있는 것처럼 보인다)
        MentorRecommendation(mentor=RecommendedMentor.from_mentor(_to_public(m)), reason=FALLBACK_REASON, matched_tags=[])
        for m in picked
    ]


def _in_question(asked: str, word: str) -> bool:
    return word.replace(" ", "") in asked.replace(" ", "")


def _weight(asked: str, word: str) -> int:
    """학생이 직접 쓴 말로 맞으면 2배. 백엔드가 덧붙인 말(표시 뒤)로만 맞은 것보다 앞에 오게 한다."""
    return 2 if _in_question(asked, word) else 1


def _reason(asked: str, words: list[str], keyword: str) -> str:
    """추천 이유. 학생의 질문(asked)에 실제로 있는 말만 '질문 속'이라고 한다."""
    in_question = [w for w in words if _in_question(asked, w)]
    if in_question:
        return "질문 속 " + "·".join(f"'{w}'" for w in in_question[:2]) + f" 관련 경험이 있어요 (#{keyword})"
    return f"찾는 길과 닮은 경험이 있어요 (#{keyword})"


def _matched_tags(mentor: dict, hits: list[tuple[int, str, bool]]) -> list[str]:
    """
    추천 카드에 보일 '맞은 경험 태그'. 이번 질문과 실제로 맞은 멘토 키워드 가운데 경험 태그(tags)·진로 경로만 (주제 문장은 길어서 뺀다).
    키워드 전체가 맞은 것만 쓴다. 낱말 하나만 겹친 것은 뺀다
      (예: "해외 대학" 질문의 '대학'이 '국내 대학'과 겹쳐도 #국내 대학 을 보이지 않는다).
    학생이 직접 쓴 말로 맞은 키워드가 있으면 그것만, 없으면 덧붙인 말(답변 속 선배의 길)로 맞은 것. 최대 2개.
    hits: (맞은 정도 2=전체·1=낱말, 멘토 키워드, 학생의 말로 맞았는지).
    """
    allowed = {*mentor["tags"], *mentor["career_paths"]}
    usable = [(point, keyword, own) for point, keyword, own in hits if keyword in allowed and point >= 2]
    if any(own for _, _, own in usable):
        usable = [hit for hit in usable if hit[2]]
    return list(dict.fromkeys(keyword for _, keyword, _ in usable))[:MAX_MATCHED_TAGS]  # 멘토에 적힌 순서


def recommend_mentors(question: str) -> RecommendResponse:
    """
    질문에 맞는 멘토를 최대 3명 추천한다. 연락 가능한 멘토만 추천한다.

    지금 방식: 질문 속 단어와 멘토의 태그·주제·경로가 몇 개 겹치는지 세서, 많이 겹치는 순으로 고른다.
    부정 표현 (app/rag/conditions.py):
      - "대학 못 간", "취업 안 하고", "창업 대신" 처럼 질문이 뺀 길을 간 멘토는 추천하지 않는다 (기본 추천에서도)
      - 뺀 낱말로는 점수를 주지 않는다. 대신 멘토 키워드도 그 길을 '가지 않았다'고 하면 ('대학 안 가기') 2점
      - "자기개발", "개발도상국" 의 '개발'은 IT 개발로 보지 않는다
    추천 이유: 학생의 질문에 실제로 있는 말만 "질문 속 'X'"라고 한다.
      화면이 다시 부를 때 넘기는 말(mentor_query)에는 백엔드가 덧붙인 말(답변 속 선배의 길, "국내 대학 제외")이
      표시(MENTOR_QUERY_SEP) 뒤에 붙어 온다. 그 말로만 맞은 멘토는 "찾는 길과 닮은 경험이 있어요"라고 한다.
    학생의 말로 맞은 멘토가 한 명이라도 있으면, 덧붙인 말로만 맞은 멘토는 추천하지 않는다
      (예: "창업 시행착오" 질문에 답변 속 선배가 대학에 갔다는 이유로 대학 멘토가 끼지 않게).
    맞은 경험 태그(matched_tags): 이번 질문과 실제로 맞은 멘토의 경험 태그·진로 경로만 카드에 보인다 (_matched_tags).
      맞는 멘토가 없어 아무나 보여 줄 때(is_fallback)는 태그를 보이지 않는다.
    나중에: 이 함수 안쪽만 임베딩 기반(질문 벡터 ↔ 멘토 프로필/인터뷰 벡터 유사도)으로 바꾸면 된다.
            (main.py, schemas.py, 프론트는 그대로 둔다)
    """
    asked, _ = split_mentor_query(question)  # 학생의 질문 (표시 앞)
    cond = parse_conditions(question.replace(MENTOR_QUERY_SEP.strip(), " "))
    candidates = [m for m in _consented_mentors(cached=True) if m.get("available") and not _excluded_by(cond, m)]
    text = cond.positive_text  # 동음이의어를 가리고 제외 표현을 지운 질문

    scored: list[tuple[int, dict, list[str], str, list[tuple[int, str, bool]]]] = []
    for m in candidates:
        score = 0
        hits: list[tuple[int, str, bool]] = []  # (맞은 정도, 맞은 멘토 키워드, 학생의 말로 맞았는지) → 카드의 맞은 경험 태그
        found_words: list[str] = []  # 질문 속에서 찾은 말 (추천 이유에 쓴다)
        best_keyword = ""  # 가장 잘 맞은 멘토 키워드 (추천 이유에 태그로 붙인다)
        best_point = 0
        for keyword in _keywords(m):
            skipped = parse_conditions(keyword).excluded
            # 질문도 멘토도 그 길을 가지 않았다. 단, 질문이 찾는 길을 멘토가 가지 않았으면 아니다
            # ("해외 대학 말고 국내 대학 간 선배" ↔ '대학 안 가기')
            if skipped and skipped & cond.excluded and not skipped & cond.included:
                phrase = next((p for p in cond.excluded_phrases if parse_conditions(p).excluded & skipped), keyword)
                score += 2 * _weight(asked, phrase)
                hits.append((2, keyword, _in_question(asked, phrase)))  # '안 간' 길끼리 맞았다 = 전체가 맞은 것으로 본다
                if phrase not in found_words:
                    found_words.append(phrase)
                if (2 * _weight(asked, phrase)) > best_point:
                    best_point, best_keyword = 2 * _weight(asked, phrase), keyword
                continue
            if skipped:  # '대학 안 가기' 같은 키워드가 질문 속 '대학'(포함)과 겹쳐도 점수를 주지 않는다
                continue
            result = _match(text, keyword)
            if result is None:
                continue
            point, word = result
            score += point * _weight(asked, word)
            hits.append((point, keyword, _in_question(asked, word)))
            if word not in found_words:
                found_words.append(word)
            # 태그(#…)도 학생의 말로 맞은 키워드를 먼저 고른다 (덧붙인 말로 맞은 키워드가 이유에 붙지 않게)
            if point * _weight(asked, word) > best_point:
                best_point, best_keyword = point * _weight(asked, word), keyword
        if score > 0:
            scored.append((score, m, found_words, best_keyword, hits))

    if not scored:
        return RecommendResponse(recommendations=_fallback(candidates), is_fallback=True)

    # 학생의 말로 맞은 멘토가 있으면, 덧붙인 말로만 맞은 멘토는 뺀다
    if any(_in_question(asked, w) for _, _, words, _, _ in scored for w in words):
        scored = [item for item in scored if any(_in_question(asked, w) for w in item[2])]

    # 점수가 높은 순으로 정렬 (같으면 원래 순서 유지)
    scored.sort(key=lambda item: item[0], reverse=True)
    recommendations = [
        MentorRecommendation(
            mentor=RecommendedMentor.from_mentor(_to_public(m)),
            reason=_reason(asked, words, keyword),
            matched_tags=_matched_tags(m, hits),
        )
        for _, m, words, keyword, hits in scored[:MAX_RECOMMENDATIONS]
    ]
    return RecommendResponse(recommendations=recommendations, is_fallback=False)
