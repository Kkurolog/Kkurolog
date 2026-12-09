"""
비슷한 chunk 를 찾는 곳. (chunk 를 만들고 넣는 건 scripts/ 가 한다. backend 는 읽기만 한다)

- SupabaseVectorStore: Supabase(pgvector). 테이블·검색 함수는 supabase/migrations/0001_experience_tables.sql
  (sources / people / chunks 테이블, match_chunks 함수) 를 그대로 쓴다.
- InMemoryVectorStore: 메모리에서 검색. 테스트용, 그리고 Supabase 없이 로컬에서 돌려볼 때
  (임베딩이 들어 있는 Chunk 모양 jsonl 파일이 있어야 한다).

두 클래스 모두 search() 와 get_chunks() 만 있으면 pipeline 이 그대로 쓴다.
"""

import json
import logging
import math
import os
from collections.abc import Callable
from pathlib import Path
from typing import Protocol, TypeVar

import httpx

from app.rag.models import Chunk, ScoredChunk

MATCH_FUNCTION = "match_chunks"
PUBLIC_VISIBILITY = ["L1", "L2", "L3"]  # L0 은 허용 목록에 없으니 절대 나오지 않는다 (DECISIONS 2026-11-09)


class VectorStore(Protocol):
    def search(
        self,
        vector: list[float],
        top_k: int,
        career_paths: list[str] | None = None,
        career_fields: list[str] | None = None,
    ) -> list[ScoredChunk]:
        """
        질문 벡터와 비슷한 chunk 를 top_k 개. career_paths·career_fields(TAGS.md 의 code)를 주면
        그 태그가 있는 선배의 chunk 만 찾는다 (종류 안에서는 하나라도 겹치면 통과, 두 종류를 다 주면 둘 다 만족).
        """
        ...

    def get_chunks(self, source_id: str, indices: list[int]) -> list[Chunk]: ...


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return 0.0 if na == 0 or nb == 0 else dot / (na * nb)


class InMemoryVectorStore:
    def __init__(self, chunks: list[Chunk]) -> None:
        # L0 이나 임베딩이 없는 chunk 는 검색 대상에서 뺀다
        self._chunks = [c for c in chunks if c.visibility in PUBLIC_VISIBILITY and c.embedding]
        self._by_key = {(c.source_id, c.chunk_index): c for c in self._chunks}

    @classmethod
    def from_jsonl(cls, path: str | Path) -> "InMemoryVectorStore":
        with Path(path).open(encoding="utf-8") as f:
            return cls([Chunk.model_validate(json.loads(line)) for line in f if line.strip()])

    def search(
        self,
        vector: list[float],
        top_k: int,
        career_paths: list[str] | None = None,
        career_fields: list[str] | None = None,
    ) -> list[ScoredChunk]:
        pool = [
            c
            for c in self._chunks
            if (not career_paths or set(c.career_paths) & set(career_paths))
            and (not career_fields or set(c.career_fields) & set(career_fields))
        ]
        scored = [ScoredChunk(chunk=c, score=cosine(vector, c.embedding)) for c in pool]
        scored.sort(key=lambda s: s.score, reverse=True)
        return scored[:top_k]

    def get_chunks(self, source_id: str, indices: list[int]) -> list[Chunk]:
        return [self._by_key[(source_id, i)] for i in indices if (source_id, i) in self._by_key]

    def sources_in_period(self, year_from: int | None, year_to: int | None, limit: int) -> list[str]:
        """
        공개 글 번호를 날짜가 늦은 순으로 (글이 나온 연도가 범위 안인 것만, 날짜 없는 글은 빼고). 유사도는 보지 않는다.
        시간 조건 질문에서 '그 기간의 글'을 빠짐없이 후보로 넣는 데 쓴다 (검색 함수 match_chunks 는 50개까지만 돌려준다).
        """
        dates: dict[str, str] = {}
        for c in self._chunks:
            year = int(c.published_at[:4]) if c.published_at and c.published_at[:4].isdigit() else None
            if year is None or (year_from is not None and year < year_from) or (year_to is not None and year > year_to):
                continue
            dates[c.source_id] = c.published_at
        return sorted(dates, key=lambda s: dates[s], reverse=True)[:limit]


def _flatten_row(row: dict) -> dict:
    """chunks 테이블을 sources·people 와 함께 읽은 결과를 match_chunks 결과와 같은 모양으로 편다."""
    source = row.pop("sources", None) or {}
    person = row.pop("people", None) or {}
    return {**row, **source, "nickname": person.get("nickname", ""), "path_label": person.get("path_label")}


logger = logging.getLogger("uvicorn.error")
T = TypeVar("T")


def run_with_retry(call: Callable[[], T], retries: int = 1) -> T:
    """
    DB 요청 하나를 실행한다. 연결 문제로 바로 실패했으면 retries 번까지 다시 시도한다.
    - 다시 시도하는 것: 연결이 끊김·연결 실패 (한동안 쓰지 않은 연결을 다시 쓸 때 서버가 이미 닫았을 수 있다)
    - 다시 시도하지 않는 것: 시간 초과 (또 기다리면 학생이 두 배로 기다린다), DB 가 돌려준 오류 (다시 해도 같다)
    읽기만 하는 요청에만 쓴다 (두 번 실행돼도 결과가 같다).
    """
    for attempt in range(retries + 1):
        try:
            return call()
        except httpx.TimeoutException:
            raise
        except httpx.TransportError as err:
            if attempt >= retries:
                raise
            logger.warning("DB 요청 실패 → 다시 시도 (%s)", type(err).__name__)
    raise AssertionError("여기에 오지 않는다")  # pragma: no cover


class SupabaseVectorStore:
    """SUPABASE_URL, SUPABASE_KEY(서버 전용 service_role 키) 환경변수가 필요하다. 읽기만 한다."""

    # match_chunks 결과와 같은 이름이 되게 chunks.id 는 chunk_id 로 바꿔 읽는다
    NEIGHBOR_COLUMNS = (
        "chunk_id:id, source_id, person_id, chunk_index, question, content, topics, career_paths, "
        "career_fields, visibility, sources(title, url, published_at), people(nickname)"
    )
    # 0011_status_path_label.sql 을 실행한 DB: 택한 길(people.path_label)도 함께 읽는다
    NEIGHBOR_COLUMNS_WITH_LABEL = NEIGHBOR_COLUMNS.replace("people(nickname)", "people(nickname, path_label)")

    def __init__(self, timeout: float = 10.0, max_retries: int = 1) -> None:
        """timeout: 요청 하나의 상한(초). max_retries: 연결 문제일 때 다시 시도할 횟수 (RagSettings.store_*)."""
        from supabase import ClientOptions, create_client  # requirements-rag.txt 를 설치해야 import 된다

        self._max_retries = max_retries
        # 요청 상한은 연결(httpx)에 준다. 정하지 않으면 라이브러리 기본값 120초다
        # (ClientOptions 의 postgrest_client_timeout 은 곧 없어진다는 경고가 나와서 쓰지 않는다)
        self._client = create_client(
            os.environ["SUPABASE_URL"],
            os.environ["SUPABASE_KEY"],
            options=ClientOptions(httpx_client=httpx.Client(timeout=timeout)),
        )

    def _run(self, query):
        """요청 하나를 실행하고 결과 줄을 돌려준다 (연결 문제면 다시 시도, run_with_retry)."""
        return run_with_retry(lambda: query.execute().data, self._max_retries)

    def search(
        self,
        vector: list[float],
        top_k: int,
        career_paths: list[str] | None = None,
        career_fields: list[str] | None = None,
    ) -> list[ScoredChunk]:
        params: dict = {"query_embedding": vector, "match_count": top_k}
        if career_paths:  # match_chunks 의 태그 필터 (supabase/migrations/0001_experience_tables.sql)
            params["filter_career_paths"] = career_paths
        if career_fields:
            params["filter_career_fields"] = career_fields
        rows = self._run(self._client.rpc(MATCH_FUNCTION, params))
        return [ScoredChunk(chunk=Chunk.model_validate(row), score=row["similarity"]) for row in rows or []]

    def sources_with_field_detail(self, detail: str) -> list[str]:
        """
        분야 상세 값(people.field_detail, 예: "의학")을 가진 선배의 글 번호. 읽기만 한다.
        정식 태그가 없는 분야(etc)를 찾을 때 쓴다 (app/rag/conditions.py 의 FIELD_DETAIL_TERMS).
        """
        rows = self._run(self._client.table("people").select("source_ids").contains("field_detail", [detail]))
        return list(dict.fromkeys(sid for row in rows or [] for sid in row.get("source_ids") or []))

    def sources_in_period(self, year_from: int | None, year_to: int | None, limit: int) -> list[str]:
        """
        공개 글 번호를 날짜가 늦은 순으로 (글이 나온 연도가 범위 안인 것만, 날짜 없는 글은 빼고). 유사도는 보지 않는다.
        시간 조건 질문에서 '그 기간의 글'을 빠짐없이 후보로 넣는 데 쓴다 (검색 함수 match_chunks 는 50개까지만 돌려준다).
        """
        query = self._client.table("sources").select("id, published_at").in_("visibility", PUBLIC_VISIBILITY)
        query = query.not_.is_("published_at", "null")
        if year_from is not None:
            query = query.gte("published_at", f"{year_from}-01-01")
        if year_to is not None:
            query = query.lte("published_at", f"{year_to}-12-31")
        rows = self._run(query.order("published_at", desc=True).limit(limit))
        return [row["id"] for row in rows or []]

    def get_chunks(self, source_id: str, indices: list[int]) -> list[Chunk]:
        """검색된 chunk 의 앞뒤 chunk. 같은 글(source)이라 글의 공개 등급은 검색 때 이미 확인됐다."""
        if not indices:
            return []

        def read(columns: str) -> list[dict]:
            return self._run(
                self._client.table("chunks")
                .select(columns)
                .eq("source_id", source_id)
                .in_("chunk_index", indices)
                .in_("visibility", PUBLIC_VISIBILITY)
            ) or []

        statuses: dict[str, str] = {}
        try:
            rows = read(self.NEIGHBOR_COLUMNS_WITH_LABEL)
            found = self._run(
                self._client.table("interview_status").select("person_id, status_at_interview").eq("source_id", source_id)
            )
            statuses = {r["person_id"]: r["status_at_interview"] for r in found or []}
        except Exception:
            # 0011 을 아직 실행하지 않은 DB(칸·표가 없음): 예전처럼 읽는다 → 근황·택한 길은 답변 모델이 쓴 값
            rows = read(self.NEIGHBOR_COLUMNS)
        chunks = [Chunk.model_validate(_flatten_row(dict(row))) for row in rows]
        return [c.model_copy(update={"status_at_interview": statuses.get(c.person_id)}) for c in chunks]
