"""POST /ask/stream 테스트: 진행 단계 줄 → 마지막 답 줄, /ask 와 같은 답, 횟수 제한·입력 오류. 실제 API 는 부르지 않는다."""

import json
import time

from fastapi.testclient import TestClient

from app import config
from app.asklog import recorder as ask_log
from app.main import app
from app.rag.models import RagAnswer
from app.services import answer as answer_service

client = TestClient(app)


def stream(question: str, headers: dict | None = None):
    return client.post("/ask/stream", json={"question": question}, headers=headers or {})


def lines(res) -> list[dict]:
    return [json.loads(line) for line in res.text.splitlines() if line.strip()]


def test_stream_starts_with_progress_and_ends_with_same_answer_as_ask():
    question = "대학을 바로 가지 않은 선배들은 왜 그렇게 선택했어?"
    res = stream(question)
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/x-ndjson")
    events = lines(res)
    assert events[0] == {"type": "progress", "stage": "start"}
    assert events[-1]["type"] == "answer"
    # 마지막 줄의 답은 /ask 의 답과 같은 모양·내용이다 (log_id 는 기록 꺼짐이라 둘 다 null)
    assert events[-1]["answer"] == client.post("/ask", json={"question": question}).json()


def test_stream_rejects_empty_question_before_streaming():
    assert stream("").status_code == 422


def test_stream_uses_same_rate_limit_as_ask(monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_CLIENT_PER_MINUTE", 1)
    headers = {"X-Client-Id": "22222222-aaaa-bbbb-cccc-000000000001"}
    assert stream("질문", headers).status_code == 200
    blocked = stream("질문", headers)
    assert blocked.status_code == 429
    assert blocked.json()["detail"]


class ProgressPipeline:
    """진행 단계를 두 번 알리고 답하는 가짜 파이프라인."""

    def answer(self, question: str, progress=None, **_previous) -> RagAnswer:
        progress({"stage": "searching", "format": "cards", "topic": "대학 대신 취업한 이유"})
        progress({"stage": "writing", "posts": 3, "seniors": 2})
        return RagAnswer(answer_type="answer", answer="RAG 답변")


def test_stream_relays_pipeline_progress_in_order(monkeypatch):
    monkeypatch.setattr(config, "RAG_ENABLED", True)
    monkeypatch.setattr(answer_service, "_pipeline", ProgressPipeline())
    events = lines(stream("대학 안 가고 취업한 선배들은 왜 그랬어?"))
    assert events[:3] == [
        {"type": "progress", "stage": "start"},
        {"type": "progress", "stage": "searching", "format": "cards", "topic": "대학 대신 취업한 이유"},
        {"type": "progress", "stage": "writing", "posts": 3, "seniors": 2},
    ]
    assert events[3]["type"] == "answer" and events[3]["answer"]["answer"] == "RAG 답변"
    assert len(events) == 4


class BrokenPipeline:
    def answer(self, question: str, **_previous) -> RagAnswer:
        raise RuntimeError("boom")


def test_stream_ends_with_error_line_when_answer_fails(monkeypatch):
    monkeypatch.setattr(config, "RAG_ENABLED", True)
    monkeypatch.setattr(answer_service, "_pipeline", BrokenPipeline())
    events = lines(stream("창업한 선배 이야기"))
    assert events[0]["stage"] == "start"
    assert events[-1] == {"type": "error"}


def test_stream_saves_question_log_after_answer(monkeypatch):
    saved = []

    class FakeStore:
        def insert(self, row):
            saved.append(row)

    monkeypatch.setattr(ask_log, "ask_log_enabled", lambda: True)
    monkeypatch.setattr(ask_log, "get_store", lambda: FakeStore())
    monkeypatch.setattr(ask_log, "purge_if_due", lambda store: None)
    events = lines(stream("대학을 바로 가지 않은 선배들은 왜 그렇게 선택했어?"))
    log_id = events[-1]["answer"]["log_id"]
    deadline = time.monotonic() + 3  # 저장은 답을 보낸 뒤 따로 돈다
    while not saved and time.monotonic() < deadline:
        time.sleep(0.01)
    assert log_id and [row["id"] for row in saved] == [log_id]
