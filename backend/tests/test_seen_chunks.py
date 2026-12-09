"""
한 대화에서 같은 선배가 다시 나올 때 이미 보여 준 문장을 되풀이하지 않게 한다:
화면이 앞 답변들의 조각 번호(seen_chunk_ids)를 보내면, 그 조각을 답변 모델에 shown="true" 로 알린다 (지시문 23번).
진짜 API 는 부르지 않는다.
"""

from app.rag.adapter import to_ask_response
from app.rag.generator import SYSTEM_PROMPT, ContextDoc, build_user_message, format_documents
from tests.test_rag_pipeline import CHUNKS, answer_output, make_chunk, pipeline


def test_shown_chunks_are_marked_in_documents():
    doc = ContextDoc(
        source_id="p1", title="t", display_name="졸업생", published_at="2024-09-27",
        chunks=[make_chunk("p1", 1, "대학 이야기"), make_chunk("p1", 2, "창업 이야기")],
        shown_chunk_ids=frozenset({"p1-02"}),
    )
    text = format_documents([doc])
    assert '<chunk id="p1-01" visibility="L3">' in text
    assert '<chunk id="p1-02" visibility="L3" shown="true">' in text
    assert 'shown="true"' in build_user_message("창업 이야기", [doc])


def test_nothing_is_marked_without_seen_chunks():
    doc = ContextDoc(source_id="p1", title="t", display_name="졸업생", published_at=None, chunks=[CHUNKS[0]])
    assert "shown=" not in format_documents([doc])


def test_prompt_tells_the_model_what_shown_means():
    assert 'shown="true"' in SYSTEM_PROMPT and "이미 읽은 내용" in SYSTEM_PROMPT


def test_pipeline_marks_only_chunks_seen_in_this_conversation():
    """앞 답변이 p1-02 를 근거로 썼다. 이번에도 p1 이 넘어가면 p1-02 만 '이미 보여 준 내용'이다 (앞뒤 조각은 아니다)."""
    p, gen = pipeline(answer_output(["p1-03"]))
    result = p.answer("창업하고 대학 간 선배?", seen_chunk_ids=["p1-02", "p9-01"])
    docs = gen.calls[0][1]
    assert [c.chunk_id for c in docs[0].chunks] == ["p1-01", "p1-02", "p1-03"]
    assert docs[0].shown_chunk_ids == frozenset({"p1-02"})
    assert result.trace.retrieval["shown_chunks"] == 1
    # 이미 보여 준 조각도 근거로 쓸 수 있고(버리지 않는다), 답은 그대로 나간다
    assert result.answer_type == "answer"


def test_first_question_marks_nothing():
    p, gen = pipeline(answer_output(["p1-02"]))
    result = p.answer("창업하고 대학 간 선배?")
    assert all(doc.shown_chunk_ids == frozenset() for doc in gen.calls[0][1])
    assert result.trace.retrieval["shown_chunks"] == 0


def test_response_carries_used_chunk_ids_for_the_next_request():
    p, _ = pipeline(answer_output(["p1-02", "p1-03"]))
    res = to_ask_response(p.answer("창업하고 대학 간 선배?"))
    assert res.used_chunk_ids == ["p1-02", "p1-03"]
    # 답이 아니면 비어 있다
    p, _ = pipeline(answer_output(["p9-99"]))
    assert to_ask_response(p.answer("창업 이야기")).used_chunk_ids == []


def test_ask_passes_seen_chunk_ids_to_the_pipeline(monkeypatch):
    from fastapi.testclient import TestClient

    from app import config
    from app.main import app
    from app.rag.models import RagAnswer
    from app.services import answer as answer_service

    class Spy:
        kwargs: dict = {}

        def answer(self, question, **kwargs):
            Spy.kwargs = kwargs
            return RagAnswer(answer_type="answer", answer="답")

    monkeypatch.setattr(config, "RAG_ENABLED", True)
    monkeypatch.setattr(answer_service, "_pipeline", Spy())
    client = TestClient(app)
    res = client.post("/ask", json={"question": "창업 이야기", "seen_chunk_ids": ["p1-02"]})
    assert res.status_code == 200 and res.json()["used_chunk_ids"] == []
    assert Spy.kwargs["seen_chunk_ids"] == ["p1-02"]
    assert client.post("/ask", json={"question": "창업 이야기"}).status_code == 200  # 안 보내도 된다 (예전 화면)
    assert Spy.kwargs["seen_chunk_ids"] == []
    too_many = {"question": "q", "seen_chunk_ids": [f"p-{i}" for i in range(201)]}
    assert client.post("/ask", json=too_many).status_code == 422
    assert client.post("/ask", json={"question": "q", "seen_chunk_ids": ["x" * 61]}).status_code == 422
