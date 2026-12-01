"""
질문 기록(app/asklog) 테스트. 진짜 Supabase 는 부르지 않는다 (가짜 저장소를 끼운다).
여기 나오는 질문은 모두 테스트용으로 지어낸 문장이다 (실제 학생 질문을 옮기지 않는다).
"""

import json
import logging
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import config
from app.asklog import recorder
from app.asklog import store as store_module
from app.main import app
from app.rag.config import RagSettings
from app.rag.generator import ClaudeGenerator
from app.rag.intent import ClaudeIntentAnalyzer, IntentResult
from app.rag.models import RagAnswer, Usage
from app.rag.pipeline import RagPipeline
from app.rag.store import InMemoryVectorStore
from app.services import answer as answer_service
from tests.test_rag_pipeline import CHUNKS, FakeEmbedder, FakeGenerator, answer_output

client = TestClient(app)


class FakeAskLogStore:
    def __init__(self, fail: bool = False) -> None:
        self.rows: list[dict] = []
        self.purged: list[int] = []
        self.fail = fail

    def insert(self, row: dict) -> None:
        if self.fail:
            raise RuntimeError("DB 연결 실패")
        self.rows.append(row)

    def purge(self, days: int) -> int:
        self.purged.append(days)
        return 0


@pytest.fixture
def store(monkeypatch) -> FakeAskLogStore:
    fake = FakeAskLogStore()
    monkeypatch.setattr(recorder, "get_store", lambda: fake)
    return fake


def ask(question: str, **extra):
    headers = {"X-Client-Id": "client-id-1234567890", "X-Forwarded-For": "203.0.113.7"}
    return client.post("/ask", json={"question": question, **extra}, headers=headers)


class FakeAnalyzer:
    def __init__(self, result):
        self.result = result

    def analyze(self, question, previous_question=None):
        return self.result


def use_pipeline(monkeypatch, intent: IntentResult | None, output=None) -> None:
    """가짜 임베딩·저장소·답변 모델로 만든 진짜 RagPipeline 을 /ask 에 끼운다."""
    pipeline = RagPipeline(
        FakeEmbedder(),
        InMemoryVectorStore(CHUNKS),
        FakeGenerator(output or answer_output(["p1-02"])),
        RagSettings(similarity_floor=0.5),
        FakeAnalyzer(intent) if intent else None,
    )
    monkeypatch.setattr(config, "RAG_ENABLED", True)
    monkeypatch.setattr(answer_service, "_pipeline", pipeline)


# ---------------------------------------------------------------------------
# 켜고 끄기
# ---------------------------------------------------------------------------


def test_saved_by_default_and_response_carries_log_id(store):
    data = ask("대학을 바로 가지 않은 선배 이야기가 궁금해").json()
    assert len(store.rows) == 1
    row = store.rows[0]
    assert data["log_id"] == row["id"] and uuid.UUID(row["id"])
    assert row["question"] == "대학을 바로 가지 않은 선배 이야기가 궁금해"
    assert row["answer_type"] == "answer" and row["route"] == "demo"
    assert isinstance(row["total_ms"], int)


def test_not_saved_when_disabled(store, monkeypatch):
    monkeypatch.setenv("ASK_LOG_ENABLED", "false")
    res = ask("대학을 바로 가지 않은 선배 이야기가 궁금해")
    assert res.status_code == 200 and res.json()["log_id"] is None
    assert store.rows == []


def test_skipped_silently_without_supabase_keys(caplog):
    """demo 모드(Supabase 키 없음): 오류도 경고도 없이 저장만 건너뛴다."""
    assert store_module.get_store() is None  # conftest 가 키를 지웠다
    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        res = ask("대학을 바로 가지 않은 선배 이야기가 궁금해")
    assert res.status_code == 200 and res.json()["log_id"] is None
    assert res.json()["answer"]
    assert not [r for r in caplog.records if "질문 기록" in r.getMessage()]


def test_store_is_built_only_when_both_keys_exist(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    assert store_module.get_store() is None
    monkeypatch.setenv("SUPABASE_KEY", "test-key")
    assert isinstance(store_module.get_store(), store_module.SupabaseAskLogStore)


# ---------------------------------------------------------------------------
# 실패해도 답변은 나간다 / 로그에 질문 글이 없다
# ---------------------------------------------------------------------------


def test_answer_is_fine_when_saving_fails(monkeypatch, caplog):
    monkeypatch.setattr(recorder, "get_store", lambda: FakeAskLogStore(fail=True))
    question = "갭이어를 보낸 선배는 뭘 했어"
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        res = ask(question)
    assert res.status_code == 200 and res.json()["answer"]
    messages = [r.getMessage() for r in caplog.records]
    assert any("질문 기록 저장 실패" in m and "RuntimeError" in m for m in messages)
    assert not [m for m in messages if question in m]  # 서버 로그에 질문 글을 찍지 않는다


def test_answer_is_fine_when_store_cannot_be_built(monkeypatch):
    def broken():
        raise RuntimeError("설정 오류")

    monkeypatch.setattr(recorder, "get_store", broken)
    res = ask("갭이어를 보낸 선배는 뭘 했어")
    assert res.status_code == 200 and res.json()["log_id"] is None


# ---------------------------------------------------------------------------
# 누구인지 알 수 있는 정보는 어디에도 들어가지 않는다
# ---------------------------------------------------------------------------


def test_row_has_no_ip_client_id_or_request_extras(store):
    ask(
        "더 자세히 알려줘",
        previous_question="앞에서 물어본 질문 문장",
        previous_answer="앞에서 받은 답변 문장",
        seen_source_ids=["seen-post-1"],
        previous_source_ids=["prev-post-1"],
    )
    row = store.rows[0]
    dumped = json.dumps(row, ensure_ascii=False)
    for secret in ("203.0.113.7", "testclient", "client-id-1234567890", "앞에서 물어본 질문 문장",
                   "앞에서 받은 답변 문장", "seen-post-1", "prev-post-1"):
        assert secret not in dumped
    assert not [key for key in row if key in ("ip", "client_id", "previous_answer", "previous_question", "name", "email")]


# ---------------------------------------------------------------------------
# 규칙으로 바로 끝나는 길도 빠짐없이 기록된다
# ---------------------------------------------------------------------------


def test_crisis_regex_is_saved_as_sensitive_without_copying_the_fixed_text(store):
    data = ask("요즘 너무 죽고 싶어").json()
    row = store.rows[0]
    assert data["answer_type"] == "safety" and data["log_id"] == row["id"] and data["sensitive"] is True
    assert row["route"] == "crisis_regex" and row["sensitive"] is True and row["emotional_state"] == "T0"
    assert row["fixed_reply"] == "safety" and row["answer"] is None  # 고정 문구는 종류만 남긴다
    assert row["question"] == "요즘 너무 죽고 싶어"  # 민감한 질문도 그대로 저장한다


def test_crisis_shown_again_is_recorded_as_short_notice(store):
    ask("요즘 너무 죽고 싶어", crisis_notice_shown=True)
    assert store.rows[0]["fixed_reply"] == "safety_short"


def test_demo_fast_greeting_and_keywords_are_saved(store):
    ask("안녕")
    ask("주제밖 질문이에요")
    ask("근거없음 테스트")
    assert [(r["route"], r["fixed_reply"], r["answer_type"]) for r in store.rows] == [
        ("demo", "greeting", "off_topic"),
        ("demo", "off_topic", "off_topic"),
        ("demo", "no_evidence", "no_evidence"),
    ]
    assert not [r for r in store.rows if r["sensitive"] or r["answer"]]


def test_rate_limited_request_is_not_saved(store, monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_GLOBAL_PER_DAY", 0)
    assert ask("창업한 선배 있어?").status_code == 429
    assert store.rows == []


def test_pipeline_build_failure_is_saved_as_temporary_error(store, monkeypatch):
    monkeypatch.setattr(config, "RAG_ENABLED", True)
    monkeypatch.setattr(answer_service, "_pipeline", None)

    def broken(*args, **kwargs):
        raise RuntimeError("키 없음")

    monkeypatch.setattr("app.rag.pipeline.build_pipeline_from_env", broken)
    ask("창업 이야기")
    row = store.rows[0]
    assert row["route"] == "error" and row["temporary_error"] is True and row["fixed_reply"] == "temporary_error"


def test_fake_pipeline_without_trace_still_saves(store, monkeypatch):
    """파이프라인이 처리 과정을 주지 않아도(옛 구현·가짜) 기록은 남는다."""

    class Plain:
        def answer(self, question, **_):
            return RagAnswer(answer_type="answer", answer="테스트 답변")

    monkeypatch.setattr(config, "RAG_ENABLED", True)
    monkeypatch.setattr(answer_service, "_pipeline", Plain())
    ask("창업 이야기")
    assert store.rows[0]["answer"] == "테스트 답변" and store.rows[0]["route"] == "search"


# ---------------------------------------------------------------------------
# 실제 파이프라인의 처리 과정이 기록에 담긴다
# ---------------------------------------------------------------------------


def test_search_answer_records_retrieval_timings_and_settings(store, monkeypatch):
    intent = IntentResult(intent="career_question", career_paths=["startup"], user_context="18세, 창업 준비 중")
    use_pipeline(monkeypatch, intent)
    data = ask("창업 대학 선배 있어?").json()
    row = store.rows[0]
    assert data["answer_type"] == "answer" and row["route"] == "search" and row["sensitive"] is False
    assert row["answer"] == data["answer"] and row["fixed_reply"] is None  # 모델이 쓴 답변은 글을 저장한다
    assert row["intent"] == "career_question" and row["emotional_state"] == "none"
    assert row["user_context"] == "18세, 창업 준비 중"
    assert row["used_source_ids"] == ["p1"] and row["used_chunk_ids"] == ["p1-02"]
    retrieval = row["retrieval"]
    assert retrieval["posts"][0]["source_id"] == "p1" and retrieval["posts"][0]["score"] > 0
    assert retrieval["posts"][0]["nicknames"] == ["새벽"] and retrieval["career_paths"] == ["startup"]
    assert retrieval["tag_search"] is True and retrieval["posts"][0]["tagged"] is True
    assert {"intent", "retrieve", "context", "generate", "total"} <= set(row["timings"])
    assert row["settings"]["top_k"] == 8 and row["settings"]["similarity_floor"] == 0.5
    assert row["settings"]["claude_model"] and row["settings"]["tag_reserved_posts"] == 2
    # 가짜 모델은 토큰 수를 주지 않는다 → 비워 둔다 (0 으로 채우지 않는다)
    assert row["input_tokens"] is None and row["usage"] is None
    json.dumps(row)  # DB 로 보낼 수 있는 모양이어야 한다


def test_retrieval_record_never_contains_text_or_real_names(store, monkeypatch):
    use_pipeline(monkeypatch, IntentResult(intent="career_question"))
    ask("창업 대학 선배 있어?")
    dumped = json.dumps(store.rows[0]["retrieval"], ensure_ascii=False)
    assert "창업 후 대학" not in dumped and "제목" not in dumped  # 조각 원문·글 제목은 남기지 않는다


@pytest.mark.parametrize(
    "intent, route, fixed, sensitive",
    [
        (IntentResult(intent="unclear", emotional_state="T1", feeling="우울"), "emotional", "T1", True),
        (IntentResult(intent="smalltalk", emotional_state="T2", feeling="속상"), "emotional", "T2", True),
        (IntentResult(intent="unclear", emotional_state="T3"), "emotional", "T3", True),
        (IntentResult(intent="about_service", emotional_state="T5"), "emotional", "T5", False),
        (IntentResult(intent="smalltalk", emotional_state="T0"), "crisis_intent", "safety", True),
        (IntentResult(intent="greeting"), "fixed", "greeting", False),
        (IntentResult(intent="about_service", about_aspect="privacy"), "fixed", "about:privacy", False),
        (IntentResult(intent="mentor_request"), "mentor", "mentor", False),
    ],
)
def test_fixed_replies_record_their_kind_and_sensitivity(store, monkeypatch, intent, route, fixed, sensitive):
    use_pipeline(monkeypatch, intent)
    res = ask("테스트용 문장")
    assert res.status_code == 200
    row = store.rows[0]
    assert (row["route"], row["fixed_reply"], row["sensitive"]) == (route, fixed, sensitive)
    # 응답의 sensitive 도 같은 판정이다 (프론트가 대화 제목을 중립 제목으로 고정하는 데 쓴다)
    assert res.json()["sensitive"] is sensitive
    assert row["answer"] is None and row["retrieval"] is None


def test_emotional_career_question_t4_is_answered_and_not_sensitive(store, monkeypatch):
    """T4(감정 낱말이 붙은 진로 고민)는 선배 이야기로 답한다 → '답하지 못한 질문'을 볼 때 빠지면 안 된다."""
    use_pipeline(monkeypatch, IntentResult(intent="career_question", emotional_state="T4", feeling="막막"))
    data = ask("창업 대학 때문에 막막해").json()
    row = store.rows[0]
    assert row["answer_type"] == "answer" and row["emotional_state"] == "T4" and row["sensitive"] is False
    assert data["sensitive"] is False  # T4 는 질문 글이 대화 제목이 된다


def test_listen_button_is_sensitive(store, monkeypatch):
    use_pipeline(monkeypatch, IntentResult(intent="smalltalk"))
    data = ask("조금 더 이야기할래요").json()
    assert (store.rows[0]["route"], store.rows[0]["fixed_reply"], store.rows[0]["sensitive"]) == ("listen_button", "listen", True)
    assert data["sensitive"] is True


def test_follow_up_records_the_rewritten_question(store, monkeypatch):
    intent = IntentResult(intent="career_question", standalone_question="창업 대학 선배의 이야기를 더 자세히 알려줘")
    use_pipeline(monkeypatch, intent)
    ask("더 자세히 알려줘", previous_question="창업 대학 선배 있어?")
    row = store.rows[0]
    assert row["is_follow_up"] is True and row["standalone_question"] == "창업 대학 선배의 이야기를 더 자세히 알려줘"
    assert row["question"] == "더 자세히 알려줘"


def test_no_evidence_and_generator_error_are_recorded(store, monkeypatch):
    use_pipeline(monkeypatch, IntentResult(intent="career_question"), answer_output([]).model_copy(update={"answer_type": "no_evidence"}))
    ask("창업 대학 선배 있어?")
    assert (store.rows[0]["answer_type"], store.rows[0]["fixed_reply"]) == ("no_evidence", "no_evidence")

    class Broken:
        def generate(self, *args, **kwargs):
            raise TimeoutError("시간 초과")

    pipeline = answer_service._pipeline
    pipeline.generator = Broken()
    ask("창업 대학 선배 있어?")
    row = store.rows[1]
    assert row["route"] == "error" and row["temporary_error"] is True and row["retrieval"]["posts"]


# ---------------------------------------------------------------------------
# 토큰 수: 모델 응답의 usage 를 읽어 기록까지 전달한다
# ---------------------------------------------------------------------------


def claude_response(payload: dict, model: str, input_tokens: int, output_tokens: int):
    return SimpleNamespace(
        stop_reason="end_turn",
        model=model,
        usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens),
        content=[SimpleNamespace(type="text", text=json.dumps(payload, ensure_ascii=False))],
    )


class FakeMessages:
    def __init__(self, response):
        self.response = response

    def create(self, **kwargs):
        return self.response


def test_generator_and_analyzer_pass_usage_along():
    answer = claude_response(answer_output(["p1-02"]).model_dump(), "claude-test-answer", 5000, 700)
    generator = ClaudeGenerator(
        "claude-opus-5-5", "medium", 1000, use_fallbacks=False, client=SimpleNamespace(messages=FakeMessages(answer))
    )
    output = generator.generate("창업 대학", [])
    assert output.usage == Usage(model="claude-test-answer", input_tokens=5000, output_tokens=700)
    assert "usage" not in output.model_dump()  # 모델이 쓴 값이 아니므로 내보내는 모양에는 넣지 않는다

    intent = claude_response({"intent": "career_question"}, "claude-test-intent", 3000, 40)
    analyzer = ClaudeIntentAnalyzer("claude-haiku-5-5", client=SimpleNamespace(messages=FakeMessages(intent)))
    result = analyzer.analyze("창업한 선배 있어?")
    assert result.usage == Usage(model="claude-test-intent", input_tokens=3000, output_tokens=40)
    assert "usage" not in result.model_dump()  # 평가 스크립트의 캐시에 섞이지 않는다


def test_token_usage_reaches_the_saved_row(store, monkeypatch):
    intent = IntentResult(intent="career_question")
    intent.usage = Usage(model="claude-test-intent", input_tokens=3000, output_tokens=40)
    output = answer_output(["p1-02"])
    output.usage = Usage(model="claude-test-answer", input_tokens=5000, output_tokens=700)
    use_pipeline(monkeypatch, intent, output)
    ask("창업 대학 선배 있어?")
    row = store.rows[0]
    assert (row["input_tokens"], row["output_tokens"]) == (8000, 740)
    assert (row["answer_model"], row["intent_model"]) == ("claude-test-answer", "claude-test-intent")
    assert row["usage"]["answer"]["output_tokens"] == 700


# ---------------------------------------------------------------------------
# 보관 기간: 기본은 꺼짐. 켜면 하루에 한 번만 지운다
# ---------------------------------------------------------------------------


def test_purge_is_off_by_default(store):
    ask("안녕")
    assert store.purged == []


def test_purge_runs_once_a_day_when_enabled(store, monkeypatch):
    monkeypatch.setenv("ASK_LOG_RETENTION_DAYS", "180")
    ask("안녕")
    ask("안녕")
    assert store.purged == [180]


# ---------------------------------------------------------------------------
# Supabase 저장소: 요청 모양
# ---------------------------------------------------------------------------


class FakeHttp:
    def __init__(self, status: int = 201, body: bytes = b""):
        self.calls: list[dict] = []
        self.status, self.body = status, body

    def request(self, method, url, params=None, json=None, headers=None):
        self.calls.append({"method": method, "url": url, "json": json, "headers": headers})
        return SimpleNamespace(status_code=self.status, content=self.body, json=self._parsed)

    def _parsed(self):
        return json.loads(self.body)


def test_supabase_store_posts_one_row():
    http = FakeHttp()
    store = store_module.SupabaseAskLogStore("https://example.supabase.co/rest/v1/", "test-key", client=http)
    store.insert({"id": "x", "question": "테스트용 문장"})
    call = http.calls[0]
    assert (call["method"], call["url"]) == ("POST", "https://example.supabase.co/rest/v1/ask_logs")
    assert call["headers"]["Prefer"] == "return=minimal" and call["json"]["id"] == "x"


def test_supabase_store_error_never_carries_the_question():
    http = FakeHttp(status=400, body=json.dumps({"code": "23514", "message": "테스트용 문장 값이 틀림"}).encode())
    store = store_module.SupabaseAskLogStore("https://example.supabase.co", "test-key", client=http)
    with pytest.raises(store_module.StoreError) as err:
        store.insert({"id": "x", "question": "테스트용 문장"})
    assert "테스트용 문장" not in str(err.value) and err.value.code == "23514"


def test_title_is_sent_for_questions_and_dropped_for_sensitive_answers(store, monkeypatch):
    """대화 제목 후보(title)는 응답으로 나간다. 민감한 답이면 main.py 가 비운다 (화면은 날짜 제목)."""
    use_pipeline(monkeypatch, IntentResult(intent="career_question", title="창업한 선배 이야기"))
    assert ask("창업한 선배 있어?").json()["title"] == "창업한 선배 이야기"
    use_pipeline(monkeypatch, IntentResult(intent="unclear", emotional_state="T1", title="잘못 들어온 제목"))
    data = ask("테스트용 문장").json()
    assert data["sensitive"] is True and data["title"] is None
    assert ask("죽고 싶어").json()["title"] is None  # 위기 정규식은 의도 분석 전이라 처음부터 없다
