"""
DB(Supabase) 요청의 대기 시간 상한·다시 시도 (app/rag/store.py), 일시 오류의 단계·종류 기록 (pipeline, asklog/recorder.py).
진짜 DB·API 는 부르지 않는다.
"""

import httpx
import pytest

from app import config
from app.asklog.recorder import build_row
from app.rag.config import RagSettings
from app.rag.messages import TEMPORARY_ERROR_MESSAGE
from app.rag.models import AnswerTrace, error_name
from app.rag.pipeline import RagPipeline
from app.rag.store import InMemoryVectorStore, SupabaseVectorStore, run_with_retry
from app.schemas import AskResponse
from app.services import answer as answer_service
from tests.test_rag_pipeline import CHUNKS, FakeEmbedder, FakeGenerator, answer_output


class Flaky:
    """처음 fail 번은 오류를 내고 그 뒤로는 값을 돌려주는 요청."""

    def __init__(self, error: Exception, fail: int = 1) -> None:
        self.error, self.fail, self.calls = error, fail, 0

    def __call__(self):
        self.calls += 1
        if self.calls <= self.fail:
            raise self.error
        return "rows"

    execute = property(lambda self: lambda: type("Result", (), {"data": self()})())  # query.execute().data 모양


# ---- 다시 시도 규칙 ----


def test_connection_error_is_retried_once():
    call = Flaky(httpx.RemoteProtocolError("Server disconnected"))
    assert run_with_retry(call, retries=1) == "rows" and call.calls == 2


def test_connection_error_twice_is_raised():
    call = Flaky(httpx.ConnectError("no route"), fail=2)
    with pytest.raises(httpx.ConnectError):
        run_with_retry(call, retries=1)
    assert call.calls == 2


def test_timeout_is_not_retried():
    """시간 초과는 다시 시도하지 않는다 (학생이 두 배로 기다리지 않게)."""
    call = Flaky(httpx.ReadTimeout("slow"))
    with pytest.raises(httpx.ReadTimeout):
        run_with_retry(call, retries=1)
    assert call.calls == 1


def test_other_errors_are_not_retried():
    """DB 가 돌려준 오류(잘못된 요청 등)는 다시 해도 같다."""
    call = Flaky(ValueError("bad request"))
    with pytest.raises(ValueError):
        run_with_retry(call, retries=1)
    assert call.calls == 1


def test_no_retry_when_retries_is_zero():
    call = Flaky(httpx.ConnectError("no route"))
    with pytest.raises(httpx.ConnectError):
        run_with_retry(call, retries=0)
    assert call.calls == 1


def test_store_requests_go_through_retry():
    store = object.__new__(SupabaseVectorStore)  # 진짜 연결 없이 _run 만 본다
    store._max_retries = 1
    query = Flaky(httpx.ReadError("connection reset"))
    assert store._run(query) == "rows" and query.calls == 2


def test_supabase_client_gets_the_timeout(monkeypatch):
    """요청 상한을 정하지 않으면 라이브러리 기본값(120초)이다. 설정한 값이 실제 연결에 들어가는지 본다 (연결은 하지 않는다)."""
    pytest.importorskip("supabase")  # requirements-rag.txt 를 설치한 환경에서만
    monkeypatch.setenv("SUPABASE_URL", "https://db.example.invalid")
    monkeypatch.setenv("SUPABASE_KEY", "a.b.c")
    store = SupabaseVectorStore(timeout=7, max_retries=0)
    assert store._client.postgrest.session.timeout == httpx.Timeout(7)
    assert store._max_retries == 0
    assert RagSettings().store_timeout_seconds == 10.0 and RagSettings().store_max_retries == 1


# ---- 일시 오류: 어느 단계에서 어떤 종류였는지 ----


class BrokenStore(InMemoryVectorStore):
    """정한 단계에서 오류를 내는 저장소."""

    def __init__(self, chunks, fail_in: str) -> None:
        super().__init__(chunks)
        self.fail_in = fail_in

    def search(self, *args, **kwargs):
        if self.fail_in == "search":
            raise httpx.ConnectError("no route")
        return super().search(*args, **kwargs)

    def get_chunks(self, *args, **kwargs):
        if self.fail_in == "get_chunks":
            raise httpx.ReadTimeout("slow")
        return super().get_chunks(*args, **kwargs)


def failing_pipeline(fail_in: str, generator=None):
    gen = generator or FakeGenerator(answer_output(["p1-02"]))
    return RagPipeline(FakeEmbedder(), BrokenStore(CHUNKS, fail_in), gen, RagSettings(similarity_floor=0.5))


@pytest.mark.parametrize(
    "fail_in, stage, kind",
    [("search", "retrieve", "httpx.ConnectError"), ("get_chunks", "context", "httpx.ReadTimeout")],
)
def test_store_failure_records_stage_and_error_type(fail_in, stage, kind):
    result = failing_pipeline(fail_in).answer("창업 이야기")
    assert result.failed and result.answer == TEMPORARY_ERROR_MESSAGE
    assert (result.trace.error_stage, result.trace.error_type) == (stage, kind)
    assert result.trace.route == "error"


def test_generator_failure_records_generate_stage():
    class BrokenGenerator:
        def generate(self, question, docs, intent=None):
            raise RuntimeError("답이 max_tokens 에서 잘렸어요")

    result = failing_pipeline("none", BrokenGenerator()).answer("창업 이야기")
    assert (result.trace.error_stage, result.trace.error_type) == ("generate", "builtins.RuntimeError")


def test_successful_answer_has_no_error_fields():
    result = failing_pipeline("none").answer("창업 이야기")
    assert result.answer_type == "answer"
    assert result.trace.error_stage is None and result.trace.error_type is None


def test_error_name_has_package_but_no_message():
    assert error_name(httpx.ConnectError("비밀 글")) == "httpx.ConnectError"
    assert error_name(ValueError("질문 글 조각")) == "builtins.ValueError"


def test_pipeline_build_failure_records_build_stage(monkeypatch):
    def broken():
        raise KeyError("OPENAI_API_KEY")

    monkeypatch.setattr(config, "RAG_ENABLED", True)
    monkeypatch.setattr(answer_service, "get_rag_pipeline", broken)
    response, trace = answer_service.answer_with_trace("창업 이야기")
    assert response.temporary_error is True
    assert (trace.error_stage, trace.error_type) == ("build", "builtins.KeyError")


# ---- 질문 기록: retrieval 칸에 함께 저장한다 ----


def response():
    return AskResponse(answer="잠시 후 다시", sources=[], has_enough_evidence=False, answer_type="no_evidence",
                       temporary_error=True)


def test_ask_log_row_keeps_error_stage_and_type_without_message():
    trace = AnswerTrace(route="error", fixed_reply="temporary_error", error_stage="retrieve",
                        error_type="httpx.ConnectError")
    row = build_row("log-1", "질문", response(), trace, total_ms=10)
    assert row["retrieval"] == {"error_stage": "retrieve", "error_type": "httpx.ConnectError"}
    # 검색 기록이 이미 있으면(답 쓰기 단계에서 실패) 그 옆에 더한다
    trace.retrieval, trace.error_stage = {"hits": 3, "posts": []}, "generate"
    row = build_row("log-2", "질문", response(), trace, total_ms=10)
    assert row["retrieval"] == {"hits": 3, "posts": [], "error_stage": "generate", "error_type": "httpx.ConnectError"}


def test_ask_log_row_is_unchanged_without_error():
    trace = AnswerTrace(retrieval={"hits": 3})
    assert build_row("log-3", "질문", response(), trace, total_ms=10)["retrieval"] == {"hits": 3}
    assert build_row("log-4", "질문", response(), AnswerTrace(), total_ms=10)["retrieval"] is None
