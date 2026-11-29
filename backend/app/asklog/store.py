"""
질문 기록: Supabase 쓰기 (REST API, httpx). 표: supabase/migrations/0005_ask_logs.sql

- 키: SUPABASE_KEY = service_role(Secret) 키 (RAG·메일과 같은 값). 서버에서만 쓴다.
- 키가 없으면 get_store() 가 None 을 돌려준다 → 기록만 건너뛴다 (demo 모드에서 오류가 나지 않게).
- 테스트는 이 클래스 대신 같은 메서드를 가진 가짜(tests/test_ask_log.py 의 FakeAskLogStore)를 끼운다.
  recorder.get_store 를 monkeypatch 하면 된다.
- 오류 문구에 질문 글을 넣지 않는다 (StoreError 는 상태 코드·경로만 담는다).
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Any

import httpx

from app.mail.store import StoreError, base_rest_url

TIMEOUT_SECONDS = 10


class SupabaseAskLogStore:
    def __init__(self, url: str, key: str, client: httpx.Client | None = None) -> None:
        self._base = base_rest_url(url)
        self._headers = {"apikey": key, "Authorization": f"Bearer {key}"}
        self._client = client or httpx.Client(timeout=TIMEOUT_SECONDS)

    def _request(
        self, method: str, path: str, *, params: dict[str, str] | None = None, json: Any = None, prefer: str | None = None
    ) -> Any:
        headers = dict(self._headers)
        if prefer:
            headers["Prefer"] = prefer
        try:
            response = self._client.request(method, f"{self._base}/{path}", params=params, json=json, headers=headers)
        except httpx.HTTPError as err:
            raise StoreError(f"Supabase 연결 실패: {type(err).__name__} ({method} {path})") from None
        if response.status_code >= 400:
            # PostgREST 오류 본문에는 값(질문 글)이 섞일 수 있어 code 만 남긴다
            code = ""
            try:
                code = str(response.json().get("code", ""))
            except ValueError:
                pass
            raise StoreError(f"Supabase 오류 {response.status_code} {code} ({method} {path})", code)
        return response.json() if response.content else None

    def insert(self, row: dict) -> None:
        """기록 한 줄을 넣는다."""
        self._request("POST", "ask_logs", json=row, prefer="return=minimal")

    # ------------------------------------------------------------------ 좋아요·싫어요
    def get_for_feedback(self, log_id: str) -> dict | None:
        """평가를 받아도 되는 기록인지 판단하는 데 필요한 칸만 읽는다 (질문·답변 글은 읽지 않는다)."""
        rows = self._request(
            "GET",
            "ask_logs",
            params={"select": "id,created_at,answer_type,temporary_error,sensitive", "id": f"eq.{log_id}"},
        ) or []
        return rows[0] if rows else None

    def set_rating(self, log_id: str, rating: str, reason: str | None, rated_at: str) -> bool:
        """평가를 적는다 (다시 보내면 덮어쓴다). 적었으면 True, 그 사이 기록이 사라졌으면 False."""
        rows = self._request(
            "PATCH",
            "ask_logs",
            params={"id": f"eq.{log_id}"},
            json={"rating": rating, "rating_reason": reason, "rated_at": rated_at},
            prefer="return=representation",
        ) or []
        return bool(rows)

    # ------------------------------------------------------------------ 보관 기간
    def purge(self, days: int) -> int:
        """days 일보다 오래된 기록을 지우고 지운 개수를 돌려준다 (DB 함수 purge_ask_logs)."""
        result = self._request("POST", "rpc/purge_ask_logs", json={"p_days": days})
        return result if isinstance(result, int) else 0


@lru_cache(maxsize=2)
def _store_for(url: str, key: str) -> SupabaseAskLogStore:
    return SupabaseAskLogStore(url, key)  # 연결을 다시 쓰려고 한 번만 만든다


def get_store() -> SupabaseAskLogStore | None:
    """환경변수로 store 를 만든다. SUPABASE_URL·SUPABASE_KEY 가 없으면 None (기록을 건너뛴다)."""
    url, key = os.getenv("SUPABASE_URL", "").strip(), os.getenv("SUPABASE_KEY", "").strip()
    if not url or not key:
        return None
    return _store_for(url, key)
