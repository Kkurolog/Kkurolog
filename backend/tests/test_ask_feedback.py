"""
POST /ask/feedback (좋아요·싫어요) 테스트. 진짜 Supabase 는 부르지 않는다 (가짜 저장소).
여기 나오는 질문은 모두 테스트용으로 지어낸 문장이다.
"""

import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app import config
from app.asklog import recorder
from app.asklog import store as store_module
from app.mail import timeutil
from app.main import app

client = TestClient(app)


class FakeAskLogStore:
    """ask_logs 표 흉내: 기록 번호 → 한 줄."""

    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}
        self.fail = False

    def insert(self, row: dict) -> None:
        self.rows[row["id"]] = {**row, "created_at": timeutil.to_iso(timeutil.now())}

    def get_for_feedback(self, log_id: str) -> dict | None:
        if self.fail:
            raise RuntimeError("DB 연결 실패")
        row = self.rows.get(log_id)
        keys = ("id", "created_at", "answer_type", "temporary_error", "sensitive")
        return {key: row[key] for key in keys} if row else None

    def set_rating(self, log_id: str, rating: str, reason: str | None, rated_at: str) -> bool:
        if log_id not in self.rows:
            return False
        self.rows[log_id].update(rating=rating, rating_reason=reason, rated_at=rated_at)
        return True

    def purge(self, days: int) -> int:
        return 0


@pytest.fixture
def store(monkeypatch) -> FakeAskLogStore:
    fake = FakeAskLogStore()
    monkeypatch.setattr(recorder, "get_store", lambda: fake)
    return fake


def ask(question: str) -> str:
    """질문을 보내고 그 기록 번호를 돌려준다 (demo 답변)."""
    return client.post("/ask", json={"question": question}).json()["log_id"]


def feedback(log_id, rating="up", reason=None, headers=None):
    body = {"log_id": log_id, "rating": rating}
    if reason is not None:
        body["reason"] = reason
    return client.post("/ask/feedback", json=body, headers=headers or {})


# ---------------------------------------------------------------------------
# 정상
# ---------------------------------------------------------------------------


def test_thumbs_up_is_written_on_the_same_row(store):
    log_id = ask("대학을 바로 가지 않은 선배 이야기가 궁금해")
    res = feedback(log_id, "up")
    assert res.status_code == 200 and res.json() == {"status": "saved"}
    row = store.rows[log_id]
    assert row["rating"] == "up" and row["rating_reason"] is None and row["rated_at"]
    assert len(store.rows) == 1  # 새 줄을 만들지 않는다


def test_thumbs_down_then_reason_overwrites(store):
    """화면은 싫어요를 누르는 즉시 저장하고, 이유를 고르면 이유를 붙여 다시 보낸다."""
    log_id = ask("대학을 바로 가지 않은 선배 이야기가 궁금해")
    assert feedback(log_id, "down").status_code == 200
    assert (store.rows[log_id]["rating"], store.rows[log_id]["rating_reason"]) == ("down", None)
    assert feedback(log_id, "down", "too_shallow").status_code == 200
    assert (store.rows[log_id]["rating"], store.rows[log_id]["rating_reason"]) == ("down", "too_shallow")


def test_sending_again_overwrites_and_clears_the_reason(store):
    log_id = ask("대학을 바로 가지 않은 선배 이야기가 궁금해")
    feedback(log_id, "down", "seems_wrong")
    feedback(log_id, "up")
    assert (store.rows[log_id]["rating"], store.rows[log_id]["rating_reason"]) == ("up", None)


def test_no_evidence_answer_can_be_rated(store):
    log_id = ask("근거없음 테스트")
    assert store.rows[log_id]["answer_type"] == "no_evidence"
    assert feedback(log_id, "down", "not_relevant").status_code == 200


@pytest.mark.parametrize("reason", ["not_relevant", "too_shallow", "hard_to_read", "seems_wrong"])
def test_every_reason_is_accepted(store, reason):
    log_id = ask("대학을 바로 가지 않은 선배 이야기가 궁금해")
    assert feedback(log_id, "down", reason).status_code == 200


# ---------------------------------------------------------------------------
# 받지 않는 경우
# ---------------------------------------------------------------------------


def test_unknown_log_id_is_404(store):
    res = feedback(str(uuid.uuid4()))
    assert res.status_code == 404 and res.json()["detail"]
    assert store.rows == {}


def test_old_record_is_410(store, monkeypatch):
    log_id = ask("대학을 바로 가지 않은 선배 이야기가 궁금해")
    later = timeutil.now() + timedelta(hours=24, minutes=1)
    monkeypatch.setattr(timeutil, "now", lambda: later)
    assert feedback(log_id).status_code == 410
    assert "rating" not in store.rows[log_id] or store.rows[log_id]["rating"] is None


def test_record_just_inside_the_window_is_accepted(store, monkeypatch):
    log_id = ask("대학을 바로 가지 않은 선배 이야기가 궁금해")
    later = timeutil.now() + timedelta(hours=23, minutes=50)
    monkeypatch.setattr(timeutil, "now", lambda: later)
    assert feedback(log_id).status_code == 200


@pytest.mark.parametrize(
    "body",
    [
        {"log_id": "not-a-uuid", "rating": "up"},
        {"log_id": str(uuid.uuid4()), "rating": "maybe"},
        {"log_id": str(uuid.uuid4()), "rating": "down", "reason": "자유롭게 쓴 글"},  # 자유 입력은 받지 않는다
        {"log_id": str(uuid.uuid4()), "rating": "up", "reason": "too_shallow"},  # 이유는 싫어요에만
        {"rating": "up"},
    ],
)
def test_invalid_values_are_422(store, body):
    assert client.post("/ask/feedback", json=body).status_code == 422


@pytest.mark.parametrize("question", ["요즘 너무 죽고 싶어", "안녕", "주제밖 질문이에요"])
def test_crisis_and_fixed_replies_cannot_be_rated(store, question):
    """위기·감정 안내와 인사·무관 안내에는 화면에 버튼이 없다. 번호를 직접 보내도 받지 않는다."""
    log_id = ask(question)
    assert feedback(log_id).status_code == 409
    assert store.rows[log_id].get("rating") is None


def test_temporary_error_answer_cannot_be_rated(store):
    log_id = ask("대학을 바로 가지 않은 선배 이야기가 궁금해")
    store.rows[log_id]["temporary_error"] = True
    assert feedback(log_id).status_code == 409


def test_404_when_logging_is_off_or_keys_are_missing(store, monkeypatch):
    log_id = ask("대학을 바로 가지 않은 선배 이야기가 궁금해")
    monkeypatch.setenv("ASK_LOG_ENABLED", "false")
    assert feedback(log_id).status_code == 404
    monkeypatch.delenv("ASK_LOG_ENABLED")
    monkeypatch.setattr(recorder, "get_store", lambda: None)  # Supabase 키 없음 (demo 모드)
    assert feedback(log_id).status_code == 404


def test_store_failure_is_502_not_500(store):
    log_id = ask("대학을 바로 가지 않은 선배 이야기가 궁금해")
    store.fail = True
    res = feedback(log_id)
    assert res.status_code == 502 and res.json()["detail"]


# ---------------------------------------------------------------------------
# 호출 횟수 제한 (/ask 와 같은 방식, 카운터는 따로)
# ---------------------------------------------------------------------------


def test_feedback_is_rate_limited_per_client(store, monkeypatch):
    monkeypatch.setattr(config, "FEEDBACK_LIMIT_CLIENT_PER_MINUTE", 2)
    log_id = ask("대학을 바로 가지 않은 선배 이야기가 궁금해")
    headers = {"X-Client-Id": "client-id-1234567890"}
    assert feedback(log_id, headers=headers).status_code == 200
    assert feedback(log_id, headers=headers).status_code == 200
    blocked = feedback(log_id, headers=headers)
    assert blocked.status_code == 429 and blocked.headers["Retry-After"]
    assert "질문" not in blocked.json()["detail"]  # 질문 횟수 문구를 그대로 쓰지 않는다


def test_feedback_does_not_use_up_the_question_limit(store, monkeypatch):
    monkeypatch.setattr(config, "RATE_LIMIT_CLIENT_PER_DAY", 2)
    headers = {"X-Client-Id": "client-id-1234567890"}
    log_id = client.post("/ask", json={"question": "창업한 선배 있어?"}, headers=headers).json()["log_id"]
    for _ in range(5):
        assert feedback(log_id, headers=headers).status_code == 200
    assert client.post("/ask", json={"question": "창업한 선배 있어?"}, headers=headers).status_code == 200


def test_feedback_row_never_gets_who_pressed(store):
    log_id = ask("대학을 바로 가지 않은 선배 이야기가 궁금해")
    feedback(log_id, "down", "hard_to_read", headers={"X-Client-Id": "client-id-1234567890", "X-Forwarded-For": "203.0.113.7"})
    dumped = str(store.rows[log_id])
    assert "client-id-1234567890" not in dumped and "203.0.113.7" not in dumped and "testclient" not in dumped


# ---------------------------------------------------------------------------
# Supabase 저장소: 요청 모양
# ---------------------------------------------------------------------------


class FakeHttp:
    def __init__(self, rows: list[dict]):
        self.calls: list[dict] = []
        self.rows = rows

    def request(self, method, url, params=None, json=None, headers=None):
        self.calls.append({"method": method, "url": url, "params": params, "json": json, "headers": headers})
        return SimpleNamespace(status_code=200, content=b"[]", json=lambda: self.rows)


def test_supabase_store_reads_only_what_it_needs_and_patches_by_id():
    http = FakeHttp([{"id": "x", "created_at": "2026-11-29T10:00:00+00:00", "answer_type": "answer"}])
    store = store_module.SupabaseAskLogStore("https://example.supabase.co", "test-key", client=http)
    assert store.get_for_feedback("x")["answer_type"] == "answer"
    read = http.calls[0]
    assert read["method"] == "GET" and read["params"]["id"] == "eq.x"
    assert "question" not in read["params"]["select"] and "answer," not in read["params"]["select"] + ","

    assert store.set_rating("x", "down", "too_shallow", "2026-11-29T19:00:00+09:00") is True
    write = http.calls[1]
    assert write["method"] == "PATCH" and write["params"] == {"id": "eq.x"}
    assert write["json"] == {"rating": "down", "rating_reason": "too_shallow", "rated_at": "2026-11-29T19:00:00+09:00"}
