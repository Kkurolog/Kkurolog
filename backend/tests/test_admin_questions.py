"""
관리자 '학생 질문' API (/admin/questions/*) 테스트. 진짜 Supabase 는 부르지 않는다 (가짜 저장소).
여기 나오는 질문은 모두 테스트용으로 지어낸 문장이다.
"""

import uuid
from datetime import timedelta
from statistics import median
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.asklog import recorder
from app.asklog import store as store_module
from app.mail import timeutil
from app.mail.store import StoreError
from app.main import app

client = TestClient(app)
PASSWORD = "test-admin-password-123"
NOW = timeutil.now().replace(microsecond=0)


def is_unanswered(row: dict) -> bool:
    return row["answer_type"] == "no_evidence" or row["topic_indirect"] or row["rating"] == "down" or row["temporary_error"]


class FakeAskLogStore:
    """ask_logs 표 흉내. 진짜 저장소(SupabaseAskLogStore)와 같은 규칙으로 거른다 (demo 줄은 언제나 뺀다)."""

    def __init__(self) -> None:
        self.rows: list[dict] = []
        self.fail = False

    def add(self, question: str, answer_type: str = "answer", days_ago: float = 0, **changes) -> str:
        row = {
            "id": str(uuid.uuid4()),
            "created_at": timeutil.to_iso(NOW - timedelta(days=days_ago)),
            "question": question,
            "is_follow_up": False,
            "standalone_question": None,
            "answer_type": answer_type,
            "route": "search" if answer_type in ("answer", "no_evidence") else "fixed",
            "intent": "career_question",
            "about_aspect": None,
            "question_type": "experience",
            "answer_format": "cards" if answer_type == "answer" else None,
            "emotional_state": "none",
            "user_context": None,
            "topic_indirect": False,
            "temporary_error": False,
            "no_more": False,
            "sensitive": False,
            "answer": "테스트 답변 글" if answer_type == "answer" else None,
            "fixed_reply": None if answer_type == "answer" else answer_type,
            "retrieval": None,
            "used_source_ids": [],
            "used_chunk_ids": [],
            "total_ms": 1000,
            "timings": None,
            "answer_model": None,
            "intent_model": None,
            "input_tokens": None,
            "output_tokens": None,
            "usage": None,
            "settings": None,
            "rating": None,
            "rating_reason": None,
            "rated_at": None,
            **changes,
        }
        self.rows.append(row)
        return row["id"]

    def _visible(self) -> list[dict]:
        if self.fail:
            raise StoreError("Supabase 오류 500 (GET ask_logs)")
        return [r for r in self.rows if r["route"] != "demo"]

    def list_logs(self, *, since, answer_type, rating, unanswered, include_sensitive, offset, limit):
        rows = self._visible()
        if since:
            rows = [r for r in rows if timeutil.parse_ts(r["created_at"]) >= timeutil.parse_ts(since)]
        if answer_type:
            rows = [r for r in rows if r["answer_type"] == answer_type]
        if rating:
            rows = [r for r in rows if r["rating"] == rating]
        if unanswered:
            rows = [r for r in rows if is_unanswered(r)]
        if not include_sensitive:
            rows = [r for r in rows if not r["sensitive"]]
        rows.sort(key=lambda r: r["created_at"], reverse=True)
        columns = store_module.LIST_COLUMNS.split(",")
        return [{c: r[c] for c in columns} for r in rows[offset:offset + limit]], len(rows)

    def get_log(self, log_id):
        if self.fail:
            raise StoreError("Supabase 오류 500 (GET ask_logs)")
        return next((dict(r) for r in self.rows if r["id"] == log_id), None)

    def summary(self, days):
        """DB 함수 ask_logs_summary 와 같은 규칙 (supabase/migrations/0006_ask_logs_summary.sql)."""
        rows = self._visible()
        if days:
            rows = [r for r in rows if timeutil.parse_ts(r["created_at"]) >= NOW - timedelta(days=days)]
        count = lambda test: sum(1 for r in rows if test(r))  # noqa: E731
        times = [r["total_ms"] for r in rows if r["answer_type"] == "answer" and r["total_ms"] is not None]
        return {
            "total": len(rows),
            "searched": count(lambda r: r["answer_type"] in ("answer", "no_evidence")),
            "answered": count(lambda r: r["answer_type"] == "answer"),
            "no_evidence": count(lambda r: r["answer_type"] == "no_evidence" and not r["temporary_error"]),
            "temporary_error": count(lambda r: r["temporary_error"]),
            "topic_indirect": count(lambda r: r["topic_indirect"]),
            "unanswered": count(is_unanswered),
            "thumbs_up": count(lambda r: r["rating"] == "up"),
            "thumbs_down": count(lambda r: r["rating"] == "down"),
            "crisis": count(lambda r: r["answer_type"] == "safety"),
            "sensitive": count(lambda r: r["sensitive"]),
            "median_ms": int(median(times)) if times else None,
            "input_tokens": sum(r["input_tokens"] or 0 for r in rows),
            "output_tokens": sum(r["output_tokens"] or 0 for r in rows),
        }


@pytest.fixture
def store(monkeypatch) -> FakeAskLogStore:
    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)
    monkeypatch.setattr(timeutil, "now", lambda: NOW)
    fake = FakeAskLogStore()
    monkeypatch.setattr(recorder, "get_store", lambda: fake)
    return fake


@pytest.fixture
def headers(store):
    token = client.post("/admin/login", json={"password": PASSWORD}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def get(path: str, headers: dict, **params):
    return client.get(f"/admin/questions{path}", params=params, headers=headers)


# ---------------------------------------------------------------------------
# 로그인·설정
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["", "/summary", f"/{uuid.uuid4()}"])
def test_every_address_needs_admin_login(store, path):
    assert client.get(f"/admin/questions{path}").status_code == 401
    assert client.get(f"/admin/questions{path}", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_works_without_mail_enabled(store, headers):
    """메일 기능(MAIL_ENABLED)이 꺼져 있어도 질문 기록은 볼 수 있다 (conftest 가 MAIL_ENABLED 를 지운 상태)."""
    assert get("", headers).status_code == 200


def test_503_when_supabase_keys_are_missing(store, headers, monkeypatch):
    monkeypatch.setattr(recorder, "get_store", lambda: None)
    for path in ("", "/summary", f"/{uuid.uuid4()}"):
        res = get(path, headers)
        assert res.status_code == 503 and res.json()["detail"]


def test_store_error_is_502(store, headers):
    store.fail = True
    assert get("", headers).status_code == 502
    assert get(f"/{uuid.uuid4()}", headers).status_code == 502


def test_there_is_no_way_to_change_or_delete(store, headers):
    """보기 전용이다."""
    log_id = store.add("창업한 선배 있어?")
    for method in ("post", "put", "patch", "delete"):
        assert getattr(client, method)(f"/admin/questions/{log_id}", headers=headers).status_code == 405
    assert len(store.rows) == 1


# ---------------------------------------------------------------------------
# 목록
# ---------------------------------------------------------------------------


def test_list_is_newest_first_with_paging(store, headers):
    for i in range(25):
        store.add(f"테스트 질문 {i:02d}", days_ago=i / 100)
    first = get("", headers).json()
    assert first["total"] == 25 and first["page"] == 1 and first["page_size"] == 20 and len(first["items"]) == 20
    assert first["items"][0]["question"] == "테스트 질문 00"
    second = get("", headers, page=2, page_size=20).json()
    assert [i["question"] for i in second["items"]] == [f"테스트 질문 {i:02d}" for i in range(20, 25)]
    assert first["items"][0]["created_at"].endswith("+09:00")  # 관리자 응답의 시각은 한국 시간


def test_demo_rows_are_never_listed(store, headers):
    store.add("로컬에서 한 테스트", route="demo")
    store.add("창업한 선배 있어?")
    data = get("", headers).json()
    assert data["total"] == 1 and data["items"][0]["question"] == "창업한 선배 있어?"


def test_period_filter(store, headers):
    store.add("오늘 질문", days_ago=0.5)
    store.add("열흘 전 질문", days_ago=10)
    store.add("두 달 전 질문", days_ago=60)
    assert get("", headers, days=7).json()["total"] == 1
    assert get("", headers, days=30).json()["total"] == 2
    assert get("", headers).json()["total"] == 3
    assert get("", headers, days=3).status_code == 422  # 7·30 만 받는다


def test_answer_type_and_rating_filters(store, headers):
    store.add("답한 질문")
    store.add("근거 부족 질문", "no_evidence")
    store.add("싫어요 받은 답변", rating="down", rating_reason="too_shallow")
    store.add("좋아요 받은 답변", rating="up")
    store.add("인사", "off_topic")
    assert get("", headers, answer_type="no_evidence").json()["total"] == 1
    assert get("", headers, answer_type="off_topic").json()["total"] == 1
    down = get("", headers, rating="down").json()
    assert down["total"] == 1 and down["items"][0]["rating_reason"] == "too_shallow"
    assert get("", headers, answer_type="wrong").status_code == 422


def test_unanswered_means_no_evidence_indirect_thumbs_down_or_error(store, headers):
    store.add("잘 답한 질문")
    store.add("좋아요 받은 답변", rating="up")
    store.add("근거 부족", "no_evidence")
    store.add("주제를 직접 못 다룸", topic_indirect=True)
    store.add("싫어요", rating="down")
    store.add("일시 오류", "no_evidence", temporary_error=True)
    store.add("인사", "off_topic")
    data = get("", headers, unanswered="true").json()
    assert sorted(i["question"] for i in data["items"]) == ["근거 부족", "싫어요", "일시 오류", "주제를 직접 못 다룸"]


def test_sensitive_rows_are_hidden_by_default_and_masked_when_included(store, headers):
    store.add("일반 질문")
    crisis = store.add("민감한 말이 담긴 문장", "safety", sensitive=True, route="crisis_regex", fixed_reply="safety")
    assert get("", headers).json()["total"] == 1  # 기본 목록에는 없다
    data = get("", headers, include_sensitive="true").json()
    assert data["total"] == 2
    item = next(i for i in data["items"] if i["id"] == crisis)
    assert item["sensitive"] is True and item["question"] is None  # 목록 응답에는 글이 아예 없다
    assert "민감한 말이 담긴 문장" not in str(data)
    # 눌러서 열어야(상세) 보인다
    assert get(f"/{crisis}", headers).json()["question"] == "민감한 말이 담긴 문장"


def test_list_does_not_carry_answer_text_or_retrieval(store, headers):
    store.add("창업한 선배 있어?", retrieval={"posts": [{"source_id": "p1"}]})
    item = get("", headers).json()["items"][0]
    assert "answer" not in item and "retrieval" not in item and "posts" not in item


# ---------------------------------------------------------------------------
# 상세
# ---------------------------------------------------------------------------


def test_detail_shows_question_answer_posts_time_tokens_and_rating(store, headers):
    log_id = store.add(
        "창업한 선배 있어?",
        standalone_question=None,
        user_context="18세, 창업 준비 중",
        retrieval={
            "hits": 12, "top_score": 0.61, "tag_search": True, "career_paths": ["startup"], "career_fields": [],
            "posts": [
                {"source_id": "p1", "score": 0.61, "tagged": True, "nicknames": ["새벽"]},
                {"source_id": "p2", "score": 0.44, "tagged": False, "nicknames": ["노을", "바다"]},
            ],
        },
        used_source_ids=["p1"],
        used_chunk_ids=["p1-02"],
        timings={"intent": 400, "retrieve": 300, "context": 50, "generate": 17000, "total": 17750},
        total_ms=17800,
        answer_model="claude-test-answer",
        intent_model="claude-test-intent",
        input_tokens=8000,
        output_tokens=740,
        settings={"top_k": 8, "max_posts": 3, "similarity_floor": 0.2, "tag_reserved_posts": 2},
        rating="down",
        rating_reason="not_relevant",
        rated_at=timeutil.to_iso(NOW),
    )
    data = get(f"/{log_id}", headers).json()
    assert data["question"] == "창업한 선배 있어?" and data["answer"] == "테스트 답변 글"
    assert data["user_context"] == "18세, 창업 준비 중"
    assert [(p["source_id"], p["nicknames"], p["score"], p["tagged"], p["used"]) for p in data["posts"]] == [
        ("p1", ["새벽"], 0.61, True, True),
        ("p2", ["노을", "바다"], 0.44, False, False),
    ]
    assert data["hits"] == 12 and data["tag_search"] is True and data["career_paths"] == ["startup"]
    assert data["used_chunk_ids"] == ["p1-02"] and data["timings"]["generate"] == 17000 and data["total_ms"] == 17800
    assert (data["input_tokens"], data["output_tokens"], data["answer_model"]) == (8000, 740, "claude-test-answer")
    assert data["settings"]["top_k"] == 8
    assert (data["rating"], data["rating_reason"]) == ("down", "not_relevant") and data["rated_at"].endswith("+09:00")


def test_detail_of_fixed_reply_has_kind_instead_of_text(store, headers):
    log_id = store.add("인사", "off_topic", fixed_reply="greeting")
    data = get(f"/{log_id}", headers).json()
    assert data["answer"] is None and data["fixed_reply"] == "greeting" and data["posts"] == []


def test_detail_404_and_422(store, headers):
    assert get(f"/{uuid.uuid4()}", headers).status_code == 404
    assert get("/not-a-uuid", headers).status_code == 422


# ---------------------------------------------------------------------------
# 요약
# ---------------------------------------------------------------------------


def test_summary_counts_and_rates(store, headers):
    for ms in (10000, 20000, 60000):
        store.add("답한 질문", total_ms=ms, input_tokens=5000, output_tokens=500)
    store.add("싫어요 받은 답변", rating="down", total_ms=30000)
    store.add("좋아요 받은 답변", rating="up", total_ms=30000, topic_indirect=True)
    store.add("근거 부족", "no_evidence", total_ms=3000)
    store.add("일시 오류", "no_evidence", temporary_error=True)
    store.add("인사", "off_topic", total_ms=100)
    store.add("위기", "safety", sensitive=True, total_ms=5)
    store.add("로컬 테스트", route="demo", rating="down")  # 어떤 숫자에도 들어가지 않는다
    data = get("/summary", headers, days=7).json()
    assert data["days"] == 7 and data["total"] == 9
    # 분모 = 선배 글을 찾은 질문 (답함 5 + 근거 부족 1 + 일시 오류 1). 인사·위기 안내는 뺀다
    assert (data["searched"], data["answered"], data["no_evidence"], data["temporary_error"]) == (7, 5, 1, 1)
    assert data["answered_rate"] == round(5 / 7, 3) and data["no_evidence_rate"] == round(1 / 7, 3)
    assert (data["thumbs_up"], data["thumbs_down"], data["crisis"], data["sensitive"]) == (1, 1, 1, 1)
    assert data["unanswered"] == 4  # 근거 부족 + 일시 오류 + 싫어요 + 주제 간접
    assert data["median_ms"] == 30000  # 선배 이야기로 답한 질문만 (인사 0.1초는 섞지 않는다)
    assert (data["input_tokens"], data["output_tokens"]) == (15000, 1500)


def test_summary_period_and_empty_table(store, headers):
    empty = get("/summary", headers, days=30).json()
    assert empty["total"] == 0 and empty["answered_rate"] is None and empty["median_ms"] is None
    store.add("열흘 전 질문", days_ago=10)
    assert get("/summary", headers, days=7).json()["total"] == 0
    assert get("/summary", headers, days=30).json()["total"] == 1
    whole = get("/summary", headers).json()
    assert whole["total"] == 1 and whole["days"] is None
    assert get("/summary", headers, days=1).status_code == 422


def test_unanswered_count_matches_the_unanswered_list(store, headers):
    """요약의 '답하지 못한 질문' 수와 목록의 건수가 같은 규칙이어야 한다 (탭의 숫자와 표가 어긋나지 않게)."""
    store.add("근거 부족", "no_evidence")
    store.add("싫어요", rating="down")
    store.add("잘 답함")
    assert get("/summary", headers).json()["unanswered"] == get("", headers, unanswered="true").json()["total"] == 2


# ---------------------------------------------------------------------------
# Supabase 저장소: 요청 모양
# ---------------------------------------------------------------------------


class FakeHttp:
    def __init__(self, body, content_range="0-0/1"):
        self.calls: list[dict] = []
        self.body, self.content_range = body, content_range

    def request(self, method, url, params=None, json=None, headers=None):
        self.calls.append({"method": method, "url": url, "params": params, "json": json, "headers": headers})
        return SimpleNamespace(status_code=200, content=b"x", json=lambda: self.body, headers={"Content-Range": self.content_range})


def test_supabase_list_query_excludes_demo_and_applies_filters():
    http = FakeHttp([{"id": "x"}], content_range="0-9/57")
    store = store_module.SupabaseAskLogStore("https://example.supabase.co", "test-key", client=http)
    rows, total = store.list_logs(
        since="2026-11-22T10:00:00+09:00", answer_type=None, rating=None, unanswered=True, include_sensitive=False, offset=10, limit=10
    )
    assert total == 57 and rows == [{"id": "x"}]
    call = http.calls[0]
    params = call["params"]
    assert ("route", "neq.demo") in params and ("sensitive", "is.false") in params
    assert ("created_at", "gte.2026-11-22T10:00:00+09:00") in params
    assert ("or", "(answer_type.eq.no_evidence,topic_indirect.is.true,rating.eq.down,temporary_error.is.true)") in params
    assert ("offset", "10") in params and ("limit", "10") in params and ("order", "created_at.desc,id.desc") in params
    assert call["headers"]["Prefer"] == "count=exact"
    select = dict(params)["select"].split(",")
    assert "question" in select and "answer" not in select and "retrieval" not in select

    http.calls.clear()
    store.list_logs(since=None, answer_type="safety", rating="down", unanswered=False, include_sensitive=True, offset=0, limit=20)
    params = http.calls[0]["params"]
    assert ("answer_type", "eq.safety") in params and ("rating", "eq.down") in params
    assert not [p for p in params if p[0] in ("sensitive", "or", "created_at")]


def test_supabase_summary_calls_the_db_function():
    http = FakeHttp({"total": 3})
    store = store_module.SupabaseAskLogStore("https://example.supabase.co", "test-key", client=http)
    assert store.summary(7) == {"total": 3}
    call = http.calls[0]
    assert call["method"] == "POST" and call["url"].endswith("/rest/v1/rpc/ask_logs_summary") and call["json"] == {"p_days": 7}
    store.summary(None)
    assert http.calls[1]["json"] == {"p_days": None}
