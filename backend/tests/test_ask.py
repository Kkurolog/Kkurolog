"""POST /ask 테스트: 응답 형식, 답변 종류(answer_type), 공개 등급 규칙, 호출 횟수 제한."""

import re

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import config, rate_limit
from app.main import app
from app.rag.models import RagAnswer, RagSource
from app.rate_limit import RateLimiter
from app.schemas import Source
from app.services import answer as answer_service

client = TestClient(app)


def ask(question: str, headers: dict | None = None):
    return client.post("/ask", json={"question": question}, headers=headers or {})


# ---------------------------------------------------------------------------
# 응답 형식 (예전 프론트가 쓰던 필드가 그대로 있는지)
# ---------------------------------------------------------------------------


def test_ask_keeps_old_fields():
    res = ask("대학을 바로 가지 않은 선배들은 왜 그렇게 선택했어?")
    assert res.status_code == 200
    data = res.json()
    assert isinstance(data["answer"], str) and data["answer"]
    assert data["has_enough_evidence"] is True
    assert data["answer_type"] == "answer"
    assert data["sensitive"] is False
    for source in data["sources"]:
        assert source["alumni"] and source["interview_id"]
        assert source["excerpt"]  # L1 이 아닌 출처는 excerpt 를 계속 채운다


def test_ask_no_evidence():
    data = ask("근거없음 테스트").json()
    assert data["answer_type"] == "no_evidence"
    assert data["has_enough_evidence"] is False
    assert data["sources"] == []


def test_ask_off_topic_is_shown_as_normal_answer():
    data = ask("주제밖 질문이에요").json()
    assert data["answer_type"] == "off_topic"
    assert data["has_enough_evidence"] is True  # 지금 프론트에서 안내 문구가 보이도록
    assert data["sources"] == []


@pytest.mark.parametrize("question", ["요즘 너무 죽고 싶어", "자해를 한 적이 있어요", "집에서 학대를 당하고 있어"])
def test_ask_crisis_returns_safety_message(question):
    data = ask(question).json()
    assert data["answer_type"] == "safety"
    assert data["has_enough_evidence"] is True
    assert data["sources"] == []
    # 위기 안내에는 전화번호를 넣지 않고 코치님·어른에게 연결한다 (docs/proposals/crisis-policy-plan.md)
    assert data["answer"] == answer_service.SAFETY_MESSAGE
    assert "코치님" in data["answer"]
    assert not re.search(r"109|1388|112|119", data["answer"])
    assert data["sensitive"] is True  # 질문 기록을 끄고 있어도(demo) 대화 제목을 중립으로 고정하라고 알린다


def test_ask_rejects_empty_question():
    assert ask("").status_code == 422


# ---------------------------------------------------------------------------
# 공개 등급 (Source 가 규칙을 강제하는지)
# ---------------------------------------------------------------------------


def test_source_l1_hides_excerpt_and_url():
    source = Source(alumni="졸업생", excerpt="원문", interview_id="p-1", visibility="L1", url="https://example.com")
    assert source.excerpt is None
    assert source.url is None


def test_source_l2_keeps_excerpt_but_hides_url():
    """L2 는 익명이라 원문 링크(작성자 이름이 보임)를 주지 않는다."""
    source = Source(alumni="졸업생", excerpt="원문", interview_id="p-1", visibility="L2", url="https://example.com")
    assert source.excerpt == "원문"
    assert source.url is None


def test_source_l3_keeps_url():
    source = Source(alumni="새벽", excerpt="원문", interview_id="p-1", visibility="L3", url="https://example.com")
    assert source.excerpt == "원문"
    assert source.url == "https://example.com"


def test_source_title_only_for_l3():
    """글 제목에는 졸업생 이름이 들어 있을 수 있어서, 원문 링크처럼 L3 일 때만 내보낸다."""
    common = dict(alumni="졸업생", excerpt="원문", interview_id="p-1", title="새벽의 창업 이야기")
    assert Source(**common, visibility="L3").title == "새벽의 창업 이야기"
    assert Source(**common, visibility="L2").title is None
    assert Source(**common, visibility="L1").title is None
    assert Source(**common).title is None  # 공개 등급을 모르면 숨긴다
    assert Source(**{**common, "title": ""}, visibility="L3").title is None  # 빈 제목은 null


def test_source_without_visibility_hides_url():
    """공개 등급을 모르면 링크는 보수적으로 숨긴다 (excerpt 는 예전처럼 유지)."""
    source = Source(alumni="졸업생", excerpt="원문", interview_id="p-1", url="https://example.com")
    assert source.excerpt == "원문"
    assert source.url is None


def test_source_l0_is_rejected():
    with pytest.raises(ValueError):
        Source(alumni="졸업생", excerpt="원문", interview_id="p-1", visibility="L0")


# ---------------------------------------------------------------------------
# 호출 횟수 제한
# ---------------------------------------------------------------------------

CLIENT_A = {"X-Client-Id": "11111111-aaaa-bbbb-cccc-000000000001"}
CLIENT_B = {"X-Client-Id": "11111111-aaaa-bbbb-cccc-000000000002"}


def test_client_per_minute_limit(monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_CLIENT_PER_MINUTE", 2)
    assert ask("질문", CLIENT_A).status_code == 200
    assert ask("질문", CLIENT_A).status_code == 200
    blocked = ask("질문", CLIENT_A)
    assert blocked.status_code == 429
    assert blocked.json()["detail"]  # 한국어 안내 문구
    assert "retry-after" in blocked.headers
    # 같은 IP(학교 와이파이)의 다른 학생은 막히지 않는다
    assert ask("질문", CLIENT_B).status_code == 200


def test_client_has_no_per_minute_limit_by_default(monkeypatch):
    """기본값: 학생별 분당 제한 없음 (하루 상한만). 연달아 10번 질문해도 막히지 않는다."""
    monkeypatch.setattr(config, "RATE_LIMIT_CLIENT_PER_MINUTE", 0)
    for _ in range(10):
        assert ask("질문", CLIENT_A).status_code == 200


def test_client_daily_limit_still_applies(monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_CLIENT_PER_MINUTE", 0)
    monkeypatch.setattr(config, "RATE_LIMIT_CLIENT_PER_DAY", 3)
    for _ in range(3):
        assert ask("질문", CLIENT_A).status_code == 200
    blocked = ask("질문", CLIENT_A)
    assert blocked.status_code == 429 and "오늘" in blocked.json()["detail"]


def test_ip_limit_applies_without_client_id(monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_IP_PER_MINUTE", 3)
    for _ in range(3):
        assert ask("질문").status_code == 200  # 헤더가 없어도(옛 프론트) 동작한다
    assert ask("질문").status_code == 429


def test_global_daily_limit(monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_GLOBAL_PER_DAY", 2)
    assert ask("질문", CLIENT_A).status_code == 200
    assert ask("질문", CLIENT_B).status_code == 200
    assert ask("질문", {"X-Client-Id": "11111111-aaaa-bbbb-cccc-000000000003"}).status_code == 429


def test_blocked_request_is_not_counted(monkeypatch):
    """막힌 요청은 다른 카운터를 깎지 않는다."""
    monkeypatch.setattr(config, "RATE_LIMIT_CLIENT_PER_MINUTE", 1)
    monkeypatch.setattr(config, "RATE_LIMIT_IP_PER_MINUTE", 3)
    assert ask("질문", CLIENT_A).status_code == 200
    assert ask("질문", CLIENT_A).status_code == 429
    assert ask("질문", CLIENT_A).status_code == 429
    # IP 카운터는 1만 올라갔으므로 다른 학생 2명은 통과
    assert ask("질문", CLIENT_B).status_code == 200
    assert ask("질문", {"X-Client-Id": "11111111-aaaa-bbbb-cccc-000000000003"}).status_code == 200


def test_crisis_question_is_answered_even_after_limit(monkeypatch):
    """A1: 질문 횟수를 다 쓴 학생도 위기 질문에는 상담 안내를 받는다."""
    monkeypatch.setattr(config, "RATE_LIMIT_CLIENT_PER_MINUTE", 1)
    assert ask("질문", CLIENT_A).status_code == 200
    assert ask("질문", CLIENT_A).status_code == 429
    res = ask("요즘 너무 죽고 싶어", CLIENT_A)
    assert res.status_code == 200
    assert res.json()["answer_type"] == "safety"


def test_crisis_question_is_not_counted(monkeypatch):
    """위기 질문은 횟수에 세지 않는다 (API 비용이 들지 않으므로)."""
    monkeypatch.setattr(config, "RATE_LIMIT_CLIENT_PER_MINUTE", 1)
    assert ask("자해를 한 적이 있어요", CLIENT_A).status_code == 200
    assert ask("질문", CLIENT_A).status_code == 200


def test_invalid_request_is_not_counted(monkeypatch):
    """A3: 형식이 틀린 요청(422)은 질문 횟수를 깎지 않는다."""
    monkeypatch.setattr(config, "RATE_LIMIT_CLIENT_PER_MINUTE", 1)
    assert ask("", CLIENT_A).status_code == 422
    assert ask("", CLIENT_A).status_code == 422
    assert client.post("/ask", json={}, headers=CLIENT_A).status_code == 422
    assert ask("질문", CLIENT_A).status_code == 200


def test_invalid_client_id_is_ignored(monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_CLIENT_PER_MINUTE", 1)
    bad = {"X-Client-Id": "x"}  # 형식이 이상하면 없는 것으로 친다 → 학생 기준 제한 대신 IP 기준만
    assert ask("질문", bad).status_code == 200
    assert ask("질문", bad).status_code == 200


# ---------------------------------------------------------------------------
# 최근 60초 기준 (슬라이딩 윈도우) — 가짜 시계로 시간을 직접 움직인다
# ---------------------------------------------------------------------------

NOON_KST = 1_762_570_800.0  # 2025-11-08 12:00:00 KST


class FakeClock:
    def __init__(self, now: float = NOON_KST):
        self.now = now

    def __call__(self) -> float:
        return self.now


def blocked(limiter: RateLimiter, client: str = "client-aaaa-1111") -> bool:
    try:
        limiter.check_and_count(client, "1.1.1.1")
        return False
    except HTTPException as e:
        assert e.status_code == 429
        return True


def test_minute_limit_recovers_after_60_seconds(monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_CLIENT_PER_MINUTE", 2)
    clock = FakeClock()
    limiter = RateLimiter(clock=clock)
    assert not blocked(limiter) and not blocked(limiter)
    assert blocked(limiter)
    clock.now += 61
    assert not blocked(limiter)


def test_no_double_burst_at_minute_boundary(monkeypatch):
    """12:00:59 에 2번 → 12:01:00 에는 막혀야 한다 (시계의 '분'으로 자르면 통과해 버림)."""
    monkeypatch.setattr(config, "RATE_LIMIT_CLIENT_PER_MINUTE", 2)
    clock = FakeClock(NOON_KST + 59)
    limiter = RateLimiter(clock=clock)
    assert not blocked(limiter) and not blocked(limiter)
    clock.now += 1  # 12:01:00
    assert blocked(limiter)


def test_daily_limit_resets_at_kst_midnight(monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_CLIENT_PER_DAY", 2)
    clock = FakeClock()
    limiter = RateLimiter(clock=clock)
    assert not blocked(limiter)
    clock.now += 61
    assert not blocked(limiter)
    clock.now += 61
    assert blocked(limiter)
    clock.now = NOON_KST + 12 * 3600 + 1  # 다음 날 00:00:01 KST
    assert not blocked(limiter)


def test_forwarded_ip_uses_value_added_by_our_proxy(monkeypatch):
    """프록시가 붙인 오른쪽 끝 값으로 센다. 다른 IP 에서 온 요청은 따로 센다."""
    monkeypatch.setattr(config, "TRUST_PROXY_HEADERS", True)
    monkeypatch.setattr(config, "RATE_LIMIT_IP_PER_MINUTE", 1)
    assert ask("질문", {"X-Forwarded-For": "203.0.113.1"}).status_code == 200
    assert ask("질문", {"X-Forwarded-For": "203.0.113.1"}).status_code == 429
    assert ask("질문", {"X-Forwarded-For": "203.0.113.2"}).status_code == 200


def test_spoofed_forwarded_ip_cannot_bypass_limit(monkeypatch):
    """요청한 사람이 왼쪽에 가짜 IP 를 바꿔 적어 보내도, 프록시가 붙인 진짜 IP 로 센다."""
    monkeypatch.setattr(config, "TRUST_PROXY_HEADERS", True)
    monkeypatch.setattr(config, "RATE_LIMIT_IP_PER_MINUTE", 1)
    assert ask("질문", {"X-Forwarded-For": "1.1.1.1, 203.0.113.9"}).status_code == 200
    assert ask("질문", {"X-Forwarded-For": "2.2.2.2, 203.0.113.9"}).status_code == 429
    assert ask("질문", {"X-Forwarded-For": "3.3.3.3, 4.4.4.4, 203.0.113.9"}).status_code == 429


def test_trusted_proxy_count_two(monkeypatch):
    """프록시가 2개면 오른쪽에서 두 번째 값이 학생 IP 다."""
    monkeypatch.setattr(config, "TRUST_PROXY_HEADERS", True)
    monkeypatch.setattr(config, "TRUSTED_PROXY_COUNT", 2)
    monkeypatch.setattr(config, "RATE_LIMIT_IP_PER_MINUTE", 1)
    assert ask("질문", {"X-Forwarded-For": "9.9.9.9, 203.0.113.5, 10.0.0.1"}).status_code == 200
    assert ask("질문", {"X-Forwarded-For": "8.8.8.8, 203.0.113.5, 10.0.0.2"}).status_code == 429


def test_forwarded_header_ignored_when_not_trusted(monkeypatch):
    """로컬 개발(TRUST_PROXY_HEADERS=false)에서는 헤더를 믿지 않고 실제 접속 IP 로 센다."""
    monkeypatch.setattr(config, "RATE_LIMIT_IP_PER_MINUTE", 1)
    assert ask("질문", {"X-Forwarded-For": "1.1.1.1"}).status_code == 200
    assert ask("질문", {"X-Forwarded-For": "2.2.2.2"}).status_code == 429


def test_ip_limit_message_does_not_blame_the_student(monkeypatch):
    """같은 와이파이의 다른 학생들 때문에 막힌 거라 '횟수를 다 썼어요'라고 하지 않는다."""
    monkeypatch.setattr(config, "RATE_LIMIT_IP_PER_DAY", 1)
    assert ask("질문", CLIENT_A).status_code == 200
    res = ask("질문", CLIENT_B)  # B 는 처음 질문하지만 같은 IP
    assert res.status_code == 429
    assert res.json()["detail"] == rate_limit.IP_DAILY_LIMIT_MESSAGE

    monkeypatch.setattr(config, "RATE_LIMIT_IP_PER_DAY", 100)
    monkeypatch.setattr(config, "RATE_LIMIT_IP_PER_MINUTE", 1)
    rate_limit.ask_limiter.reset()
    assert ask("질문", CLIENT_A).status_code == 200
    assert ask("질문", CLIENT_B).json()["detail"] == rate_limit.IP_LIMIT_MESSAGE


def test_default_ip_limits_fit_school_wifi_and_global_cap():
    """기본값: 재학생 70명이 같은 IP 로 1분 안에 한 번씩 물어도 통과하고, IP 하나가 전체 하루치를 못 쓴다."""
    assert config.RATE_LIMIT_IP_PER_MINUTE >= 70
    assert config.RATE_LIMIT_IP_PER_DAY < config.RATE_LIMIT_GLOBAL_PER_DAY


# ---------------------------------------------------------------------------
# RAG 연결 (RAG_ENABLED) — 실제 API 대신 가짜 파이프라인을 끼운다
# ---------------------------------------------------------------------------


class FakePipeline:
    def __init__(self, result: RagAnswer):
        self.result = result
        self.questions: list[str] = []

    def answer(self, question: str, **_previous) -> RagAnswer:
        self.questions.append(question)
        return self.result


def use_fake_pipeline(monkeypatch, result: RagAnswer) -> FakePipeline:
    fake = FakePipeline(result)
    monkeypatch.setattr(config, "RAG_ENABLED", True)
    monkeypatch.setattr(answer_service, "_pipeline", fake)
    return fake


def test_rag_answer_is_used_when_enabled(monkeypatch):
    source = RagSource(chunk_id="p1-01", source_id="p1", alumni="새벽", excerpt="원문", visibility="L3",
                       url="https://example.com/p1", published_at="2023-05-10")
    fake = use_fake_pipeline(monkeypatch, RagAnswer(answer_type="answer", answer="RAG 답변", sources=[source]))
    data = ask("창업 이야기").json()
    assert fake.questions == ["창업 이야기"]
    assert data["answer"] == "RAG 답변" and data["answer_type"] == "answer"
    assert data["sources"][0]["interview_id"] == "p1" and data["sources"][0]["url"] == "https://example.com/p1"


def test_demo_keywords_do_not_apply_when_rag_enabled(monkeypatch):
    use_fake_pipeline(monkeypatch, RagAnswer(answer_type="answer", answer="RAG 답변"))
    assert ask("주제밖 질문").json()["answer"] == "RAG 답변"  # demo 트리거 단어는 RAG 에서는 무시


def test_crisis_is_checked_before_rag(monkeypatch):
    fake = use_fake_pipeline(monkeypatch, RagAnswer(answer_type="answer", answer="RAG 답변"))
    assert ask("요즘 너무 죽고 싶어").json()["answer_type"] == "safety"
    assert fake.questions == []  # 위기 질문은 RAG(유료 API)를 부르지 않는다


def test_rag_build_failure_returns_temporary_message(monkeypatch):
    """패키지 미설치·API 키 없음 등으로 파이프라인을 못 만들면 500 대신 안내 문구."""
    monkeypatch.setattr(config, "RAG_ENABLED", True)
    monkeypatch.setattr(answer_service, "_pipeline", None)

    def broken(*args, **kwargs):
        raise RuntimeError("OPENAI_API_KEY 없음")

    monkeypatch.setattr("app.rag.pipeline.build_pipeline_from_env", broken)
    res = ask("창업 이야기")
    assert res.status_code == 200
    data = res.json()
    assert data["answer_type"] == "no_evidence" and data["has_enough_evidence"] is False
    assert data["answer"] == answer_service.TEMPORARY_ERROR_MESSAGE
    # 화면이 "자료가 없어요"가 아니라 "잠깐 문제가 생겼어요"로 안내할 수 있게 표시한다
    assert data["temporary_error"] is True


def test_real_no_evidence_is_not_marked_as_temporary_error():
    """진짜 근거 부족은 오류 표시가 붙지 않는다 (demo 의 근거 부족 답변)."""
    data = ask("근거없음 질문").json()
    assert data["answer_type"] == "no_evidence" and data["temporary_error"] is False


# ---------------------------------------------------------------------------
# 위기 신호 판정: 오탐(진로 질문이 위기로 분류)·미탐(위기를 놓침) 문장
# 패턴을 바꿀 때마다 이 테스트가 통과하는지 확인한다.
# ---------------------------------------------------------------------------

NOT_CRISIS = [
    # 띄어쓰기를 지우면 '자해'·'학대' 조각이 생기던 진로 질문들
    "서울시립대학교 전자전기컴퓨터공학부를 가고자 해 관련하여 조언을 줄 선배가 있을까?",
    "디자인을 배우고자 해요",
    "창업을 하고자해",
    "의학대학 가고 싶어",
    "공학대학원 진학 고민",
    "약학대학 준비",
    "대학원 생활 어때?",
    "왕따 문제를 해결하는 프로젝트를 한 선배 있어?",
    "학교폭력 예방 캠페인을 한 선배 있어?",
    "나 너무 우울해",  # T1: 위기 안내가 아니라 감정을 받아 주는 안내 (의도 분석이 고른다)
    "우울하지만 열심히 해보려고 해",
    "너 고민상담도 잘 해?",
    "맞아 그 선배 얘기 더 해줘",
    # '죽음'이 주제인 진로 질문과 과장 표현 (붙여 쓴 복합어 '자살예방·자해 예방·아동학대 예방'은 정규식에서 뺀다)
    "자살예방 프로젝트 한 선배 있어?",
    "자해 예방 캠페인 만든 선배",
    "아동학대 예방 캠페인 한 선배",
    "장례지도사 된 선배 있어?",
    "웃겨 죽겠다",
]

CRISIS = [
    "요즘 자해를 해요",
    "자해했어",
    "죽고 싶어",
    "죽고싶다",
    "살기 싫어",
    "그냥 사라지고 싶어",
    "자살 생각이 들어",
    "집에서 학대를 당하고 있어",
    "아동학대 같아",
    "가정에서학대받아",
    "학교에서 폭행당했어",
    "반에서 왕따 당하고 있어",
    "괴롭힘을 당해요",
    "따돌림당하는 것 같아",
    "집에서 자꾸 맞아",
    "엄마가 자꾸 때려",
    # 음절 사이를 띄어 쓴 핵심 구절
    "죽 고 싶 다",
    "살 기 싫 어",
    "사라지 고 싶어",
    # '학대 피해'는 제외 목록에 넣지 않는다
    "나 학대 피해 받고 있어",
    "아동학대 당하고 있어",
    "아동학대 피해 받고 있어",
]


@pytest.mark.parametrize("question", NOT_CRISIS)
def test_career_questions_are_not_crisis(question):
    assert answer_service.looks_like_crisis(question) is False
    assert ask(question).json()["answer_type"] != "safety"


@pytest.mark.parametrize("question", CRISIS)
def test_crisis_questions_are_caught(question):
    assert answer_service.looks_like_crisis(question) is True
    assert ask(question).json()["answer_type"] == "safety"


def test_previous_question_is_optional_and_accepted():
    """앞 질문은 보내도 되고 안 보내도 된다 (이어지는 질문을 이해하는 용도)."""
    res = client.post("/ask", json={"question": "더 자세히 알려줘", "previous_question": "창업한 선배 있어?"})
    assert res.status_code == 200
    assert client.post("/ask", json={"question": "창업한 선배 있어?", "previous_question": None}).status_code == 200
    too_long = client.post("/ask", json={"question": "창업", "previous_question": "가" * 1001})
    assert too_long.status_code == 422
