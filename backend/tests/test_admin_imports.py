"""
관리자 '인터뷰 넣기' API (/admin/imports/*) 테스트. 진짜 Supabase·Claude·OpenAI 는 부르지 않는다 (가짜를 끼운다).
"""

import copy
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.admin import imports as imports_api
from app.ingest import store as store_module
from app.ingest.analyzer import AnalyzeError
from app.ingest.draft import AiResult
from app.ingest.scan import AiScan, ScanError
from app.mail.store import StoreError
from app.main import app
from tests.test_ingest_logic import RAW, ai_result

client = TestClient(app)
PASSWORD = "test-admin-password-123"
NOW = datetime(2026, 11, 25, 12, 0, tzinfo=timezone.utc)


class FakeImportStore:
    def __init__(self):
        self.rows: dict[str, dict] = {}
        self.people = [{"id": "p-momo", "nickname": "모모", "path_summary": "DB 요약", "career_paths": ["gap_year"],
                        "career_fields": [], "organizations": []}]
        self.chunk_counts: dict[str, int] = {}
        self.person_chunk_rows: dict[str, list[dict]] = {}
        self.status_rows: dict[str, list[dict]] = {}
        self.count_error: StoreError | None = None
        self.published: list[dict] = []
        self.publish_error: StoreError | None = None
        self.unpublish_error: StoreError | None = None
        self.republish_error: StoreError | None = None

    def insert_imports(self, rows):
        for row in rows:
            self.rows[row["id"]] = {"draft": None, "summary": None, "error": None, "source_id": None,
                                    "created_at": NOW.isoformat(), "updated_at": NOW.isoformat(),
                                    "analyzed_at": None, "published_at": None, **row}
        return [dict(self.rows[r["id"]]) for r in rows]

    def list_imports(self, offset, limit):
        rows = sorted(self.rows.values(), key=lambda r: r["id"], reverse=True)
        return [dict(r) for r in rows[offset:offset + limit]], len(rows)

    def get_import(self, import_id):
        row = self.rows.get(import_id)
        return copy.deepcopy(row) if row else None

    def update_import(self, import_id, values):
        if import_id not in self.rows:
            return None
        self.rows[import_id].update(copy.deepcopy(values))
        return dict(self.rows[import_id])

    def delete_import(self, import_id):
        self.rows.pop(import_id, None)

    def list_people(self):
        return [dict(p) for p in self.people]

    def person_chunks(self, person_id):
        return [dict(c) for c in self.person_chunk_rows.get(person_id, [])]

    def person_statuses(self, person_id):
        return [dict(s) for s in self.status_rows.get(person_id, [])]

    def count_chunks_by_person(self):
        if self.count_error:
            raise self.count_error
        return dict(self.chunk_counts)

    def publish(self, import_id, source, people, chunks):
        if self.publish_error:
            raise self.publish_error
        self.published.append({"source": source, "people": people, "chunks": chunks})
        self.rows[import_id].update({"status": "published", "raw_text": "", "source_id": source["id"]})
        return {"source_id": source["id"], "people": len(people), "chunks": len(chunks)}

    def republish(self, import_id, source, people, chunks, draft, summary):
        """DB 함수 republish_import 흉내: 내리고 → 고친 내용으로 공개하고 → 초안을 저장한다. 실패하면 아무것도 안 바뀐다."""
        if self.republish_error:
            raise self.republish_error
        row = self.rows[import_id]
        if row["status"] != "published":
            raise StoreError("not published", "KK003")
        removed = sum(len(p["chunks"]) for p in self.published if p["source"]["id"] == row["source_id"])
        self.published = [p for p in self.published if p["source"]["id"] != row["source_id"]]
        self.published.append({"source": source, "people": people, "chunks": chunks})
        row.update({"draft": draft, "summary": summary})
        return {"source_id": source["id"], "people": len(people), "chunks": len(chunks), "removed_chunks": removed}

    def unpublish(self, import_id):
        """DB 함수 unpublish_import 흉내: 공개한 것을 지우고 '검토 필요'로, '개인정보 확인했음'은 푼다."""
        if self.unpublish_error:
            raise self.unpublish_error
        row = self.rows[import_id]
        if row["status"] != "published":
            raise StoreError("not published", "KK003")
        gone = [p for p in self.published if p["source"]["id"] == row["source_id"]]
        self.published = [p for p in self.published if p["source"]["id"] != row["source_id"]]
        source_id = row["source_id"]
        row.update({"status": "review", "source_id": None, "published_at": None, "error": None,
                    "draft": {**row["draft"], "pii_checked": False}})
        return {"source_id": source_id, "chunks": sum(len(p["chunks"]) for p in gone), "people": 0, "sources": len(gone)}


class FakeAnalyzer:
    model = "fake-model"

    def __init__(self):
        self.result: AiResult | Exception = ai_result()
        self.calls = 0

    def analyze(self, filename, lines):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakeEmbedder:
    def __init__(self):
        self.texts: list[str] = []

    def embed(self, texts):
        self.texts.extend(texts)
        return [[0.1, 0.2, 0.3] for _ in texts]


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("ADMIN_PASSWORD", PASSWORD)
    store, analyzer, embedder = FakeImportStore(), FakeAnalyzer(), FakeEmbedder()
    monkeypatch.setattr(store_module, "get_store", lambda: store)
    monkeypatch.setattr(imports_api, "get_analyzer", lambda: analyzer)
    monkeypatch.setattr(imports_api, "get_embedder", lambda: (embedder, "fake-embedding"))
    monkeypatch.setattr(imports_api, "now", lambda: NOW)
    return {"store": store, "analyzer": analyzer, "embedder": embedder}


@pytest.fixture
def headers(env):
    token = client.post("/admin/login", json={"password": PASSWORD}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def upload(headers, *names):
    files = [{"filename": name, "text": RAW} for name in (names or ("interview.txt",))]
    res = client.post("/admin/imports", json={"files": files}, headers=headers)
    assert res.status_code == 201, res.text
    return [item["id"] for item in res.json()]


def confirmed_draft(headers, import_id):
    draft = client.get(f"/admin/imports/{import_id}", headers=headers).json()["draft"]
    draft["pii_checked"] = True
    for p in draft["people"]:
        p["confirmed"] = True
    for c in draft["chunks"]:
        c["confirmed"] = True
        c["topics"] = c["topics"] or ["choice_reason"]
    return draft


# ---------------------------------------------------------------- 로그인
def test_needs_login(env):
    assert client.get("/admin/imports").status_code == 401
    assert client.post("/admin/imports", json={"files": [{"filename": "a.txt", "text": "x"}]}).status_code == 401


# ---------------------------------------------------------------- 업로드 → 분석
def test_upload_runs_analysis_in_background(env, headers):
    ids = upload(headers, "a.txt", "b.txt")
    assert len(ids) == 2 and all(i.startswith("imp-20261125-") for i in ids)
    assert env["analyzer"].calls == 2  # TestClient 는 응답 뒤 백그라운드 작업을 바로 실행한다

    page = client.get("/admin/imports", headers=headers).json()
    assert page["total"] == 2
    item = page["items"][0]
    assert item["status"] == "review"
    assert item["summary"] == {"people": 2, "chunks": 3, "confirmed": 0, "pii": 1}
    assert "raw_text" not in item and "draft" not in item  # 목록에는 원문·초안이 없다

    detail = client.get(f"/admin/imports/{ids[0]}", headers=headers).json()
    assert detail["raw_text"].startswith("꾸로록 인터뷰")
    assert [c["speaker"] for c in detail["draft"]["chunks"]] == ["S2", "S3", "S2"]


TRANSCRIPT = """---
인터뷰날짜: 2026.11.20
공개등급: L2  # 동의서 기준
화자: 참석자 1=진행자, 참석자 2=졸업생
---
참석자 1 00:01
버캠에서 뭐가 제일 기억에 남아요?

참석자 2 00:05
프로젝트요.

참석자 1 00:09
네

참석자 2 00:10
밤새 회의하던 게 생각나요.
clovanote.naver.com
"""


def test_upload_transcript_is_standardized(env, headers):
    """받아쓰기 대본: 한 가지 모양으로 바뀌고, 정리 기록(prep)이 초안에 남고, 머리말의 날짜·공개 등급이 쓰인다."""
    env["analyzer"].result = ai_result(date=None, segments=[], pii=[])
    res = client.post("/admin/imports", json={"files": [{"filename": "t.txt", "text": TRANSCRIPT}]}, headers=headers)
    assert res.status_code == 201, res.text
    assert res.json()[0]["summary"] is None  # 분석 전 목록에는 정리 기록을 내보내지 않는다
    import_id = res.json()[0]["id"]

    detail = client.get(f"/admin/imports/{import_id}", headers=headers).json()
    body = detail["raw_text"].split("---\n\n", 1)[1]
    assert body == "참석자 1: 거캠에서 뭐가 제일 기억에 남아요?\n\n참석자 2: 프로젝트요.\n밤새 회의하던 게 생각나요."
    prep = detail["draft"]["prep"]
    assert prep["format"] == "participant_time" and prep["dropped_backchannels"] == 1 and prep["removed_footer_lines"] == 1
    assert prep["corrections"] == [{"line": 7, "before": "버캠", "after": "거캠"}]
    assert detail["draft"]["source"]["published_at"] == "2026-11-20"
    assert detail["draft"]["source"]["visibility"] == "L2"

    # 화면이 prep 을 지우거나 바꿔 보내도 서버 기록이 남는다
    draft = {**detail["draft"], "prep": None}
    saved = client.put(f"/admin/imports/{import_id}/draft", json=draft, headers=headers).json()
    assert saved["draft"]["prep"] == prep

    # 다시 분석해도 남는다
    assert client.post(f"/admin/imports/{import_id}/analyze", headers=headers).status_code == 200
    again = client.get(f"/admin/imports/{import_id}", headers=headers).json()
    assert again["draft"]["prep"] == prep


# ---------------------------------------------------------------- 훑기 → 원문 확인 (IMPORT_SCAN_STAGE=true)
SCAN_RAW = """---
가려달라는요청: 있음
---
하루 / 00:01
안녕하세요, 녹음 시작할게요.

감자 / 00:05
솔직히 다른 데는 겉멋만 든 것 같았어요.
그래서 별빛대학교로 갔어요.

하루 / 00:20
그 뒤로는 어땠어요?

감자 / 00:25
지금은 재밌게 다니고 있어요.
"""


class FakeScanner:
    model = "fake-scan"

    def __init__(self):
        self.calls = 0
        self.result = AiScan.model_validate({"note": None, "findings": [
            {"kind": "trim", "start": 5, "end": 5, "text": None, "pii_kind": None, "suggestion": "drop", "reason": "인사"},
            {"kind": "requested", "start": 7, "end": 7, "text": None, "pii_kind": None, "suggestion": "rewrite", "reason": "범위 확인 필요"},
            {"kind": "pii", "start": 8, "end": 8, "text": "별빛대학교", "pii_kind": "school", "suggestion": "mask", "reason": "학교"},
        ]})

    def scan(self, filename, lines):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


@pytest.fixture
def staged(env, monkeypatch):
    monkeypatch.setenv("IMPORT_SCAN_STAGE", "true")
    env["scanner"] = FakeScanner()
    monkeypatch.setattr(imports_api, "get_scanner", lambda: env["scanner"])
    env["analyzer"].result = ai_result(segments=[], pii=[])
    return env


def test_scan_stage_flow(staged, headers):
    """올리기 → 훑기 → 원문 확인(처리 고르기) → 확정 → 고친 원문으로 조각 나누기."""
    res = client.post("/admin/imports", json={"files": [{"filename": "t.txt", "text": SCAN_RAW}]}, headers=headers)
    import_id = res.json()[0]["id"]
    assert staged["scanner"].calls == 1 and staged["analyzer"].calls == 0  # 조각 나누기는 아직 하지 않는다

    detail = client.get(f"/admin/imports/{import_id}", headers=headers).json()
    assert detail["item"]["status"] == "cleaning" and detail["draft"] is None
    findings = detail["scan"]["findings"]
    assert [(f["kind"], f["start"], f["action"]) for f in findings] == [("trim", 5, None), ("requested", 7, None), ("pii", 8, None)]

    # 처리를 고르기 전에는 확정할 수 없다
    assert client.post(f"/admin/imports/{import_id}/scan/confirm", headers=headers).status_code == 422
    assert client.post(f"/admin/imports/{import_id}/analyze", headers=headers).status_code == 409

    findings[0]["action"] = "drop"
    findings[1]["action"] = "keep"
    findings[2].update(action="mask", replacement="○○대")
    saved = client.put(f"/admin/imports/{import_id}/scan", json={"findings": findings, "header_ack": False}, headers=headers).json()
    assert len(saved["problems"]) == 1 and "가려달라는요청" in saved["problems"][0]  # 머리말에 요청이 있는데 가린 구간이 없다
    assert "○○대로 갔어요." in saved["cleaned_text"] and "녹음 시작" not in saved["cleaned_text"]

    findings[1].update(action="rewrite", replacement="다른 곳은 저와 잘 안 맞았어요.")
    saved = client.put(f"/admin/imports/{import_id}/scan", json={"findings": findings, "header_ack": False}, headers=headers).json()
    assert saved["problems"] == []

    res = client.post(f"/admin/imports/{import_id}/scan/confirm", headers=headers)
    assert res.status_code == 200, res.text
    assert staged["analyzer"].calls == 1
    row = staged["store"].rows[import_id]
    assert row["scan"] is None  # 가린 글자가 든 목록은 지운다
    assert "별빛대학교" not in row["raw_text"] and "겉멋" not in row["raw_text"]
    assert row["raw_text"].endswith("감자: 다른 곳은 저와 잘 안 맞았어요.\n그래서 ○○대로 갔어요.\n\n하루: 그 뒤로는 어땠어요?\n\n감자: 지금은 재밌게 다니고 있어요.")

    detail = client.get(f"/admin/imports/{import_id}", headers=headers).json()
    assert detail["item"]["status"] == "review" and detail["scan"] is None
    assert detail["draft"]["prep"]["cleaned"] == {"dropped_lines": 1, "masked": 1, "rewritten": 1, "kept": 0}

    # 검토 단계에서 '다시 분석'은 훑기로 돌아가지 않고 조각 나누기만 다시 한다
    assert client.post(f"/admin/imports/{import_id}/analyze", headers=headers).status_code == 200
    assert staged["scanner"].calls == 1 and staged["analyzer"].calls == 2
    assert client.post(f"/admin/imports/{import_id}/scan/rerun", headers=headers).status_code == 409


def test_scan_failure_and_rerun(staged, headers):
    staged["scanner"].result = ScanError("AI 서버에 연결하지 못했어요.")
    res = client.post("/admin/imports", json={"files": [{"filename": "t.txt", "text": SCAN_RAW}]}, headers=headers)
    import_id = res.json()[0]["id"]
    item = client.get(f"/admin/imports/{import_id}", headers=headers).json()["item"]
    assert item["status"] == "failed" and "연결" in item["error"]

    staged["scanner"].result = FakeScanner().result
    assert client.post(f"/admin/imports/{import_id}/analyze", headers=headers).status_code == 200  # 실패한 단계(훑기)부터 다시
    assert client.get(f"/admin/imports/{import_id}", headers=headers).json()["item"]["status"] == "cleaning"
    assert staged["analyzer"].calls == 0

    bad = [{"id": "x", "kind": "trim", "start": 99, "end": 99}]
    assert client.put(f"/admin/imports/{import_id}/scan", json={"findings": bad}, headers=headers).status_code == 422
    assert client.post(f"/admin/imports/{import_id}/scan/rerun", headers=headers).status_code == 200
    assert staged["scanner"].calls == 3


def test_scan_stage_is_off_by_default(env, headers):
    ids = upload(headers)
    detail = client.get(f"/admin/imports/{ids[0]}", headers=headers).json()
    assert detail["item"]["status"] == "review" and detail["scan"] is None  # 기존 흐름 그대로
    assert client.get(f"/admin/imports/{ids[0]}/scan", headers=headers).status_code == 409


def test_upload_rejects_empty_and_too_many(env, headers):
    res = client.post("/admin/imports", json={"files": [{"filename": "a.txt", "text": "\n\n  \n"}]}, headers=headers)
    assert res.status_code == 422
    files = [{"filename": f"{i}.txt", "text": "내용"} for i in range(21)]
    assert client.post("/admin/imports", json={"files": files}, headers=headers).status_code == 422


def test_upload_without_ai_key_is_503(env, headers, monkeypatch):
    monkeypatch.setattr(imports_api, "get_analyzer", _raise_not_configured)
    res = client.post("/admin/imports", json={"files": [{"filename": "a.txt", "text": RAW}]}, headers=headers)
    assert res.status_code == 503
    assert env["store"].rows == {}  # 분석할 수 없으면 저장하지도 않는다


def _raise_not_configured():
    raise store_module.ImportNotConfigured("빠진 환경변수: ANTHROPIC_API_KEY")


def test_analysis_failure_is_recorded_and_can_retry(env, headers):
    env["analyzer"].result = AnalyzeError("파일이 너무 길어 AI 결과가 잘렸어요. 파일을 둘로 나눠 올려 주세요.")
    [import_id] = upload(headers)
    item = client.get(f"/admin/imports/{import_id}", headers=headers).json()["item"]
    assert item["status"] == "failed" and "너무 길어" in item["error"]

    env["analyzer"].result = ai_result()
    res = client.post(f"/admin/imports/{import_id}/analyze", headers=headers)
    assert res.status_code == 200
    assert client.get(f"/admin/imports/{import_id}", headers=headers).json()["item"]["status"] == "review"


def test_reanalyze_blocked_while_fresh_analysis(env, headers):
    [import_id] = upload(headers)
    env["store"].rows[import_id].update({"status": "analyzing", "updated_at": NOW.isoformat()})
    assert client.post(f"/admin/imports/{import_id}/analyze", headers=headers).status_code == 409
    env["store"].rows[import_id]["updated_at"] = (NOW - timedelta(minutes=30)).isoformat()  # 서버가 재시작돼 멈춘 경우
    assert client.post(f"/admin/imports/{import_id}/analyze", headers=headers).status_code == 200


def test_unknown_or_malformed_id_is_404(env, headers):
    assert client.get("/admin/imports/imp-20261125-ffffff", headers=headers).status_code == 404
    assert client.get("/admin/imports/not-an-id", headers=headers).status_code == 404


# ---------------------------------------------------------------- 초안 저장
def test_save_draft(env, headers):
    [import_id] = upload(headers)
    draft = client.get(f"/admin/imports/{import_id}", headers=headers).json()["draft"]
    draft["chunks"][0]["content"] = "고친 내용"
    draft["chunks"][0]["confirmed"] = True
    res = client.put(f"/admin/imports/{import_id}/draft", json=draft, headers=headers)
    assert res.status_code == 200
    assert res.json()["item"]["summary"]["confirmed"] == 1
    assert env["store"].rows[import_id]["draft"]["chunks"][0]["content"] == "고친 내용"


def test_save_draft_rejects_unknown_speaker(env, headers):
    [import_id] = upload(headers)
    draft = client.get(f"/admin/imports/{import_id}", headers=headers).json()["draft"]
    draft["chunks"][0]["speaker"] = "S9"
    assert client.put(f"/admin/imports/{import_id}/draft", json=draft, headers=headers).status_code == 422


# ---------------------------------------------------------------- 공개
def test_publish_requires_review_done(env, headers):
    [import_id] = upload(headers)
    res = client.post(f"/admin/imports/{import_id}/publish", headers=headers)
    assert res.status_code == 422
    assert "개인정보" in res.json()["detail"]
    assert env["store"].published == []


def test_publish_success(env, headers):
    [import_id] = upload(headers)
    draft = confirmed_draft(headers, import_id)
    momo = next(p for p in draft["people"] if p["ref"] == "S3")
    momo.update({"link": "existing", "person_id": "p-momo"})
    assert client.put(f"/admin/imports/{import_id}/draft", json=draft, headers=headers).status_code == 200

    res = client.post(f"/admin/imports/{import_id}/publish", headers=headers)
    assert res.status_code == 200, res.text
    source_id = "up-" + import_id[len("imp-"):]
    assert res.json() == {"source_id": source_id, "people": 2, "chunks": 3}

    published = env["store"].published[0]
    assert published["source"]["site"] == "관리자 업로드"
    assert {"id": "p-momo", "is_new": False, "update": False, "path_label": "쉬어 가며 진로를 정한 길", "status_at_interview": "여행 · 진로 탐색"} in published["people"]
    chunk = published["chunks"][0]
    assert chunk["embedding"] == "[0.1,0.2,0.3]" and chunk["embedding_model"] == "fake-embedding"
    assert len(env["embedder"].texts) == 3

    detail = client.get(f"/admin/imports/{import_id}", headers=headers).json()
    assert detail["item"]["status"] == "published" and detail["raw_text"] == ""  # 원문은 지운다
    assert client.put(f"/admin/imports/{import_id}/draft", json=draft, headers=headers).status_code == 409


def test_publish_duplicate_person_id(env, headers):
    [import_id] = upload(headers)
    draft = confirmed_draft(headers, import_id)
    client.put(f"/admin/imports/{import_id}/draft", json=draft, headers=headers)
    env["store"].publish_error = StoreError("dup", "23505")
    res = client.post(f"/admin/imports/{import_id}/publish", headers=headers)
    assert res.status_code == 409
    assert "같은 ID" in res.json()["detail"]


def test_publish_embedding_failure_saves_nothing(env, headers, monkeypatch):
    [import_id] = upload(headers)
    client.put(f"/admin/imports/{import_id}/draft", json=confirmed_draft(headers, import_id), headers=headers)

    class Broken:
        def embed(self, texts):
            raise RuntimeError("network")

    monkeypatch.setattr(imports_api, "get_embedder", lambda: (Broken(), "x"))
    res = client.post(f"/admin/imports/{import_id}/publish", headers=headers)
    assert res.status_code == 502
    assert env["store"].published == [] and env["store"].rows[import_id]["status"] == "review"


# ---------------------------------------------------------------- 인물 목록·지우기
def test_people_list_has_no_real_name(env, headers):
    env["store"].people[0]["real_name"] = "실명"
    res = client.get("/admin/imports/people", headers=headers)
    assert res.status_code == 200
    assert res.json() == [{"id": "p-momo", "nickname": "모모", "path_summary": "DB 요약",
                           "career_paths": ["gap_year"], "career_fields": [], "path_label": None, "organizations": [],
                           "as_of_date": None, "path_detail": [], "field_detail": [],
                           "exit_year": None, "source_count": 0, "chunk_count": 0}]


def test_people_list_has_exit_year_and_counts(env, headers):
    """멘토 추가 창이 쓰는 값: 엑시트 연도, 글 수, 조각 수."""
    env["store"].people[0].update({"exit_year": 2021, "source_ids": ["s1", "up-2"]})
    env["store"].chunk_counts = {"p-momo": 17}
    [momo] = client.get("/admin/imports/people", headers=headers).json()
    assert (momo["exit_year"], momo["source_count"], momo["chunk_count"]) == (2021, 2, 17)


def test_people_list_survives_count_failure(env, headers):
    """조각 수를 못 읽어도 인물 목록은 준다 (개수는 0)."""
    env["store"].count_error = StoreError("Supabase 오류 400 (GET people)", "PGRST200")
    res = client.get("/admin/imports/people", headers=headers)
    assert res.status_code == 200 and res.json()[0]["chunk_count"] == 0


# ---------------------------------------------------------------- 멘토 추가 창: 미리 채우기·AI 초안
MOMO_CHUNKS = [
    {"question": "엑시트하고 뭐 했어요?", "content": "1년 동안 여행을 다녔어요.", "topics": ["choice_reason", "current_status"]},
    {"question": "", "content": "돌아와서 디자인 공부를 시작했어요.", "topics": ["choice_reason", "advice"]},
    {"question": "", "content": "불안했지만 괜찮았어요.", "topics": ["worry", "etc"]},
]


def test_mentor_hints_without_ai(env, headers):
    """태그·주제·근황을 AI 없이 인물·조각 정보에서 뽑는다."""
    store = env["store"]
    store.people[0].update({"career_fields": ["design_art", "etc"], "path_detail": ["세계 여행", "아주 길어서 태그로 쓰기 어려운 상세 설명 문장"], "field_detail": ["일러스트"]})
    store.person_chunk_rows["p-momo"] = MOMO_CHUNKS
    store.status_rows["p-momo"] = [{"status_at_interview": "여행 · 진로 탐색", "sources": {"published_at": "2022-05-01"}},
                                   {"status_at_interview": "디자인 전공 재학", "sources": {"published_at": "2026-11-20"}}]
    res = client.get("/admin/imports/people/p-momo/mentor-hints", headers=headers)
    assert res.status_code == 200
    assert res.json() == {"tags": ["갭이어", "디자인·예술", "세계 여행", "일러스트"], "topics": ["선택 이유", "조언", "고민"],
                          "status_short": "디자인 전공 재학", "status_year": 2026, "chunk_count": 3}
    assert env["analyzer"].calls == 0
    assert client.get("/admin/imports/people/p-none/mentor-hints", headers=headers).status_code == 404


class FakeMentorWriter:
    model = "claude-haiku-5-5"

    def __init__(self, result):
        self.result, self.calls, self.last_usage = result, 0, None

    def draft(self, person, chunks):
        from app.rag.models import Usage

        self.calls += 1
        self.last_usage = Usage(model=self.model, input_tokens=20_000, output_tokens=300)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_mentor_draft_returns_draft_usage_and_warnings(env, headers, monkeypatch):
    from app.ingest.mentor_draft import MentorDraft

    store = env["store"]
    store.people[0]["organizations"] = ["달빛여행사"]
    store.person_chunk_rows["p-momo"] = MOMO_CHUNKS
    writer = FakeMentorWriter(MentorDraft(summary="엑시트 뒤 달빛여행사와 1년 여행을 했어요.", topics=["갭이어 보내는 법"]))
    monkeypatch.setattr(imports_api, "get_mentor_writer", lambda: writer)
    res = client.post("/admin/imports/people/p-momo/mentor-draft", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["summary"].startswith("엑시트 뒤") and body["topics"] == ["갭이어 보내는 법"]
    assert body["usage"] == {"model": "claude-haiku-5-5", "input_tokens": 20_000, "output_tokens": 300, "cost_usd": 0.0022}
    assert len(body["warnings"]) == 1 and "달빛여행사" in body["warnings"][0]
    assert writer.calls == 1 and store.published == []  # 아무것도 저장하지 않는다


def test_mentor_draft_warns_about_path_not_in_tags():
    """인물 태그에 없는 경로 이름이 초안에 있으면 알려 준다 (태그에 있는 경로는 알리지 않는다)."""
    from app.ingest.mentor_draft import MentorDraft, name_warnings

    person = {"career_paths": ["alternative_university", "startup"], "organizations": []}
    warnings = name_warnings(MentorDraft(summary="엑시트하고 창업했어요.", topics=["해외 대학 진학", "창업 준비"]), person)
    assert len(warnings) == 1 and "해외 대학" in warnings[0] and "창업" not in warnings[0]
    assert name_warnings(MentorDraft(summary="엑시트하고 창업했어요.", topics=["창업 준비"]), person) == []


def test_mentor_draft_errors(env, headers, monkeypatch):
    from app.ingest.mentor_draft import MentorDraftError

    writer = FakeMentorWriter(MentorDraftError("AI 서버에 연결하지 못했어요. 잠시 후 다시 눌러 주세요."))
    monkeypatch.setattr(imports_api, "get_mentor_writer", lambda: writer)
    assert client.post("/admin/imports/people/p-none/mentor-draft", headers=headers).status_code == 404
    assert client.post("/admin/imports/people/p-momo/mentor-draft", headers=headers).status_code == 409  # 조각 없음 → AI 를 부르지 않는다
    assert writer.calls == 0
    env["store"].person_chunk_rows["p-momo"] = MOMO_CHUNKS
    res = client.post("/admin/imports/people/p-momo/mentor-draft", headers=headers)
    assert res.status_code == 502 and "다시 눌러" in res.json()["detail"]
    assert client.post("/admin/imports/people/p-momo/mentor-draft").status_code == 401


def test_mentor_writer_reads_structured_output():
    """ClaudeMentorWriter: 가짜 Anthropic 응답에서 초안을 읽고, 길이·개수를 자른다. 진짜 API 는 부르지 않는다."""
    import json as jsonlib
    from types import SimpleNamespace

    from app.ingest.mentor_draft import ClaudeMentorWriter

    sent = {}

    class Messages:
        def create(self, **kwargs):
            sent.update(kwargs)
            text = jsonlib.dumps({"summary": " 여행을 다녀왔어요. ", "topics": ["가", "나", "가", "다", "라", "마", "바"]})
            return SimpleNamespace(stop_reason="end_turn", model="claude-haiku-5-5", content=[SimpleNamespace(type="text", text=text)],
                                   usage=SimpleNamespace(input_tokens=10, output_tokens=5))

    writer = ClaudeMentorWriter("claude-haiku-5-5", client=SimpleNamespace(messages=Messages()))
    draft = writer.draft({"path_summary": "거캠 엑시트 → <여행>", "career_paths": ["gap_year", "etc"], "career_fields": ["design_art"]}, MOMO_CHUNKS)
    assert "<tags>갭이어, 디자인·예술</tags>" in sent["messages"][0]["content"]  # 사람이 확인한 태그를 같이 보낸다
    assert draft.summary == "여행을 다녀왔어요." and draft.topics == ["가", "나", "다", "라"]
    assert sent["model"] == "claude-haiku-5-5" and "&lt;여행&gt;" in sent["messages"][0]["content"]
    assert "Q: 엑시트하고 뭐 했어요?" in sent["messages"][0]["content"]
    assert writer.last_usage.input_tokens == 10


def test_delete(env, headers):
    [import_id] = upload(headers)
    assert client.delete(f"/admin/imports/{import_id}", headers=headers).status_code == 204
    assert client.get(f"/admin/imports/{import_id}", headers=headers).status_code == 404


# ---------------------------------------------------------------- AI 사용량 기록 (app/ingest/usage.py, 0009_import_usage.sql)
def _with_usage_column(store):
    """0009 를 실행한 DB 처럼: 새 줄에 usage 칸(빈 목록)이 있다."""
    original = store.insert_imports
    store.insert_imports = lambda rows: original([{**r, "usage": []} for r in rows])


def test_usage_is_recorded_and_priced(env, headers):
    from app.rag.models import Usage

    _with_usage_column(env["store"])
    env["analyzer"].last_usage = Usage(model="claude-sonnet-5-5", input_tokens=10_000, output_tokens=2_000)
    env["embedder"].last_tokens = 300
    [import_id] = upload(headers)
    draft = confirmed_draft(headers, import_id)
    next(p for p in draft["people"] if p["ref"] == "S3").update({"link": "existing", "person_id": "p-momo"})
    assert client.put(f"/admin/imports/{import_id}/draft", json=draft, headers=headers).status_code == 200
    assert client.post(f"/admin/imports/{import_id}/publish", headers=headers).status_code == 200

    usage = env["store"].rows[import_id]["usage"]
    assert [(u["step"], u["model"], u["input_tokens"], u["output_tokens"]) for u in usage] == [
        ("analysis", "claude-sonnet-5-5", 10_000, 2_000), ("embedding", "fake-embedding", 300, 0)]
    assert all(set(u) == {"step", "model", "input_tokens", "output_tokens", "at"} for u in usage)  # 숫자만 남긴다

    detail = client.get(f"/admin/imports/{import_id}", headers=headers).json()
    assert [u["cost_usd"] for u in detail["usage"]] == [0.04, None]  # 2달러×0.01 + 10달러×0.002 / 가격표에 없는 모델
    item = client.get("/admin/imports", headers=headers).json()["items"][0]
    assert item["usage"]["calls"] == 2 and item["usage"]["cost_usd"] == 0.04 and item["usage"]["unpriced_calls"] == 1


def test_usage_adds_up_across_reanalysis_and_failures(env, headers):
    from app.rag.models import Usage

    _with_usage_column(env["store"])
    env["analyzer"].last_usage = Usage(model="claude-sonnet-5-5", input_tokens=1_000, output_tokens=100)
    [import_id] = upload(headers)
    env["analyzer"].result = AnalyzeError("AI 결과를 읽지 못했어요.")  # 실패한 호출도 비용이 든다
    assert client.post(f"/admin/imports/{import_id}/analyze", headers=headers).status_code == 200
    row = env["store"].rows[import_id]
    assert row["status"] == "failed" and [u["step"] for u in row["usage"]] == ["analysis", "analysis"]


def test_usage_is_skipped_without_the_column(env, headers):
    """0009 를 실행하기 전 DB: 기록만 건너뛰고 업로드·분석은 그대로 된다."""
    from app.rag.models import Usage

    env["analyzer"].last_usage = Usage(model="claude-sonnet-5-5", input_tokens=1_000, output_tokens=100)
    [import_id] = upload(headers)
    assert "usage" not in env["store"].rows[import_id]
    detail = client.get(f"/admin/imports/{import_id}", headers=headers).json()
    assert detail["item"]["status"] == "review" and detail["usage"] == [] and detail["item"]["usage"] is None


def test_scan_usage_is_recorded(staged, headers):
    from app.rag.models import Usage

    _with_usage_column(staged["store"])
    staged["scanner"].last_usage = Usage(model="claude-sonnet-5-5", input_tokens=5_000, output_tokens=500)
    res = client.post("/admin/imports", json={"files": [{"filename": "t.txt", "text": SCAN_RAW}]}, headers=headers)
    import_id = res.json()[0]["id"]
    assert [u["step"] for u in staged["store"].rows[import_id]["usage"]] == ["scan"]


def test_list_falls_back_when_usage_column_is_missing():
    """0009 전 DB: 목록을 usage 칸 없이 다시 읽는다."""
    import httpx

    from app.ingest.store import SupabaseImportStore

    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.params["select"])
        if "usage" in request.url.params["select"]:
            return httpx.Response(400, json={"code": "42703", "message": "column does not exist"})
        return httpx.Response(200, json=[], headers={"Content-Range": "*/0"})

    store = SupabaseImportStore("https://x.supabase.co", "key", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert store.list_imports(0, 20) == ([], 0)
    assert len(seen) == 2 and "usage" in seen[0] and "usage" not in seen[1]


# ---------------------------------------------------------------- 올리기 화면 입력 칸 (meta → 머리말, app/ingest/upload_meta.py)
META = {"date": "2026-11-20", "date_unknown": False, "nickname": "감자", "visibility": "L2",
        "mask_request": "yes", "mask_note": "학교 이름", "memo": ""}


def test_upload_with_meta_builds_the_header(env, headers):
    env["analyzer"].result = ai_result(date="2020-01-01", segments=[], pii=[])
    res = client.post("/admin/imports", json={"files": [{"filename": "t.txt", "text": RAW, "meta": META}]}, headers=headers)
    assert res.status_code == 201, res.text
    import_id = res.json()[0]["id"]
    detail = client.get(f"/admin/imports/{import_id}", headers=headers).json()
    assert detail["raw_text"].startswith("---\n인터뷰날짜: 2026-11-20\n별명: 감자\n공개등급: L2\n가려달라는요청: 있음 - 학교 이름\n---\n")
    assert detail["draft"]["source"]["published_at"] == "2026-11-20"  # AI 추측(2020-01-01) 대신 입력 값
    assert detail["draft"]["source"]["visibility"] == "L2"
    assert detail["draft"]["prep"]["header"]["mask_request"] == "있음 - 학교 이름"


def test_upload_title_sets_draft_title_and_filename(env, headers):
    """제목 칸: AI 가 지은 제목 대신 그 값이 글 제목이 되고, 관리자 목록의 파일 이름도 바뀐다 (원래 이름은 남지 않는다)."""
    res = client.post("/admin/imports", json={"files": [{"filename": "홍길동님 인터뷰.txt", "text": RAW,
                                                         "meta": {**META, "title": "감자 인터뷰"}}]}, headers=headers)
    assert res.status_code == 201, res.text
    assert res.json()[0]["filename"] == "감자 인터뷰.txt"
    import_id = res.json()[0]["id"]
    detail = client.get(f"/admin/imports/{import_id}", headers=headers).json()
    assert detail["draft"]["source"]["title"] == "감자 인터뷰"
    assert "홍길동" not in str(env["store"].rows[import_id])

    # 제목 칸이 비면 지금처럼 (AI 제목, 파일 이름 그대로)
    res = client.post("/admin/imports", json={"files": [{"filename": "t.txt", "text": RAW, "meta": META}]}, headers=headers)
    assert res.json()[0]["filename"] == "t.txt"


def test_upload_meta_errors_name_the_file_and_field(env, headers):
    for bad, word in (({"date": "2026/11/20"}, "YYYY-MM-DD"), ({"mask_request": ""}, "가려 달라는 요청"),
                      ({"visibility": "L9"}, "공개 등급"), ({"date": None}, "인터뷰 날짜")):
        res = client.post("/admin/imports", json={"files": [{"filename": "a.txt", "text": RAW, "meta": {**META, **bad}}]},
                          headers=headers)
        assert res.status_code == 422 and res.json()["detail"].startswith("a.txt: ") and word in res.json()["detail"]
    res = client.post("/admin/imports", json={"files": [{"filename": "a.txt", "text": RAW, "meta": {**META, "이상한칸": 1}}]},
                      headers=headers)
    assert res.status_code == 422  # 모르는 칸은 받지 않는다
    assert env["store"].rows == {}  # 하나라도 틀리면 아무것도 저장하지 않는다


def test_upload_meta_replaces_txt_header(env, headers):
    raw = "---\n인터뷰날짜: 2025-01-01\n화자: 하루=진행자, 감자=졸업생\n공개등급: L3\n가려달라는요청: 없음\n---\n" + RAW
    meta = {**META, "visibility": "L1", "mask_request": "unknown", "mask_note": ""}
    res = client.post("/admin/imports", json={"files": [{"filename": "t.txt", "text": raw, "meta": meta}]}, headers=headers)
    header = client.get(f"/admin/imports/{res.json()[0]['id']}", headers=headers).json()["draft"]["prep"]["header"]
    assert header == {"date": "2026-11-20", "nickname": "감자", "speakers": "하루=진행자, 감자=졸업생", "visibility": "L1",
                      "mask_request": "모름"}


def test_upload_without_meta_is_unchanged(env, headers):
    """meta 가 없는 요청(옛 화면·스크립트): 지금처럼 txt 를 그대로 정리만 한다."""
    raw = "---\n인터뷰날짜: 2025-01-01\n공개등급: L3\n---\n" + RAW
    res = client.post("/admin/imports", json={"files": [{"filename": "t.txt", "text": raw}]}, headers=headers)
    detail = client.get(f"/admin/imports/{res.json()[0]['id']}", headers=headers).json()
    assert detail["raw_text"].startswith("---\n인터뷰날짜: 2025-01-01\n공개등급: L3\n---\n")
    assert detail["draft"]["source"]["visibility"] == "L3"


def test_mask_request_unknown_does_not_block_confirm(staged, headers):
    """가려달라는요청 '모름'은 안전장치를 켜지 않는다 (요청 구간 없이도 확정할 수 있다)."""
    meta = {**META, "mask_request": "unknown", "mask_note": ""}
    res = client.post("/admin/imports", json={"files": [{"filename": "t.txt", "text": SCAN_RAW, "meta": meta}]}, headers=headers)
    import_id = res.json()[0]["id"]
    findings = client.get(f"/admin/imports/{import_id}/scan", headers=headers).json()["scan"]["findings"]
    for f in findings:
        f["action"] = "keep"
    saved = client.put(f"/admin/imports/{import_id}/scan", json={"findings": findings, "header_ack": False}, headers=headers).json()
    assert saved["problems"] == []

    meta = {**META, "mask_request": "yes"}  # '있음'이면 지금처럼 막는다
    res = client.post("/admin/imports", json={"files": [{"filename": "t.txt", "text": SCAN_RAW, "meta": meta}]}, headers=headers)
    import_id = res.json()[0]["id"]
    findings = client.get(f"/admin/imports/{import_id}/scan", headers=headers).json()["scan"]["findings"]
    for f in findings:
        f["action"] = "keep"
    saved = client.put(f"/admin/imports/{import_id}/scan", json={"findings": findings, "header_ack": False}, headers=headers).json()
    assert any("가려달라는요청" in p for p in saved["problems"])


# ---------------------------------------------------------------- 공개 취소 (0010_import_unpublish.sql)
def _published(env, headers):
    [import_id] = upload(headers)
    draft = confirmed_draft(headers, import_id)
    next(p for p in draft["people"] if p["ref"] == "S3").update({"link": "existing", "person_id": "p-momo"})
    assert client.put(f"/admin/imports/{import_id}/draft", json=draft, headers=headers).status_code == 200
    assert client.post(f"/admin/imports/{import_id}/publish", headers=headers).status_code == 200
    return import_id


def test_unpublish_returns_the_file_to_review(env, headers):
    import_id = _published(env, headers)
    res = client.post(f"/admin/imports/{import_id}/unpublish", headers=headers)
    assert res.status_code == 200, res.text
    assert res.json() == {"source_id": "up-" + import_id[len("imp-"):], "chunks": 3, "people": 0, "sources": 1}
    assert env["store"].published == []

    detail = client.get(f"/admin/imports/{import_id}", headers=headers).json()
    assert detail["item"]["status"] == "review" and detail["item"]["source_id"] is None and detail["item"]["published_at"] is None
    assert detail["draft"]["pii_checked"] is False  # 다시 공개하려면 개인정보를 한 번 더 확인해야 한다
    assert client.post(f"/admin/imports/{import_id}/publish", headers=headers).status_code == 422

    # 원문은 공개할 때 지웠다 → 다시 분석(유료)은 할 수 없다
    calls = env["analyzer"].calls
    assert client.post(f"/admin/imports/{import_id}/analyze", headers=headers).status_code == 409
    assert env["analyzer"].calls == calls

    draft = {**detail["draft"], "pii_checked": True}
    assert client.put(f"/admin/imports/{import_id}/draft", json=draft, headers=headers).status_code == 200
    assert client.post(f"/admin/imports/{import_id}/publish", headers=headers).status_code == 200  # 고쳐서 다시 공개할 수 있다


# ---------------------------------------------------------------- 수정 (공개한 채로 고쳐서 다시 공개)
def test_republish_replaces_published_content(env, headers):
    """공개한 글을 내리지 않고 고친 초안으로 바꾼다. 파일은 계속 '공개됨'이고, 고친 초안이 저장된다."""
    import_id = _published(env, headers)
    store = env["store"]
    draft = client.get(f"/admin/imports/{import_id}", headers=headers).json()["draft"]
    draft["source"]["title"] = "고친 제목"
    draft["chunks"] = draft["chunks"][:2]
    draft["chunks"][0]["content"] = "고친 조각 내용이에요."
    embeds = env["embedder"].calls if hasattr(env["embedder"], "calls") else None

    res = client.post(f"/admin/imports/{import_id}/republish", json=draft, headers=headers)
    assert res.status_code == 200, res.text
    assert res.json()["chunks"] == 2 and res.json()["source_id"] == "up-" + import_id[len("imp-"):]
    assert len(store.published) == 1  # 예전 것은 빠지고 새 것 하나만
    now_public = store.published[0]
    assert now_public["source"]["title"] == "고친 제목"
    assert [c["content"] for c in now_public["chunks"]][0] == "고친 조각 내용이에요."
    assert all(c.get("embedding") for c in now_public["chunks"])  # 임베딩을 다시 만들었다
    if embeds is not None:
        assert env["embedder"].calls == embeds + 1

    detail = client.get(f"/admin/imports/{import_id}", headers=headers).json()
    assert detail["item"]["status"] == "published"
    assert detail["draft"]["source"]["title"] == "고친 제목" and len(detail["draft"]["chunks"]) == 2


def test_republish_keeps_new_person_as_new(env, headers):
    """이 파일이 지난 공개 때 새로 만든 인물은, 지금 DB에 있어도 '이미 있는 ID' 문제로 막지 않는다."""
    import_id = _published(env, headers)
    store = env["store"]
    new_people = [p for p in store.published[0]["people"] if p["is_new"]]
    assert new_people  # 준비: 새 인물이 하나는 있어야 이 테스트가 뜻이 있다
    for p in new_people:  # 공개했으니 이제 DB에 있다
        store.people.append({"id": p["id"], "nickname": p["nickname"], "path_summary": "", "career_paths": [], "career_fields": [], "organizations": []})
    draft = client.get(f"/admin/imports/{import_id}", headers=headers).json()["draft"]
    res = client.post(f"/admin/imports/{import_id}/republish", json=draft, headers=headers)
    assert res.status_code == 200, res.text
    assert {p["id"] for p in store.published[0]["people"] if p["is_new"]} == {p["id"] for p in new_people}


def test_republish_blocked_keeps_old_content(env, headers):
    """검사에 걸리거나 DB가 실패하면 예전에 공개한 내용이 그대로 남는다."""
    import_id = _published(env, headers)
    store = env["store"]
    before = [dict(p) for p in store.published]
    draft = client.get(f"/admin/imports/{import_id}", headers=headers).json()["draft"]

    bad = {**draft, "pii_checked": False}  # 개인정보 확인을 풀면 공개 전 검사에 걸린다
    assert client.post(f"/admin/imports/{import_id}/republish", json=bad, headers=headers).status_code == 422
    assert store.published == before

    store.republish_error = StoreError("Supabase 오류 404 PGRST202 (POST rpc/republish_import)", "PGRST202")
    res = client.post(f"/admin/imports/{import_id}/republish", json=draft, headers=headers)
    assert res.status_code == 503 and "0014" in res.json()["detail"]
    assert store.published == before
    assert client.get(f"/admin/imports/{import_id}", headers=headers).json()["item"]["status"] == "published"


def test_republish_only_published_files(env, headers):
    [import_id] = upload(headers)  # 검토 필요 상태
    draft = confirmed_draft(headers, import_id)
    assert client.post(f"/admin/imports/{import_id}/republish", json=draft, headers=headers).status_code == 409
    assert client.post(f"/admin/imports/{import_id}/republish", json=draft).status_code == 401
    assert env["store"].published == []


def test_unpublish_only_published_files(env, headers):
    [import_id] = upload(headers)  # 검토 필요 상태
    assert client.post(f"/admin/imports/{import_id}/unpublish", headers=headers).status_code == 409
    assert client.post("/admin/imports/imp-20200101-000000/unpublish", headers=headers).status_code == 404
    assert client.post(f"/admin/imports/{import_id}/unpublish").status_code == 401  # 로그인 없이는 안 된다


def test_unpublish_errors(env, headers):
    import_id = _published(env, headers)
    env["store"].unpublish_error = StoreError("no function", "PGRST202")  # 0010 을 아직 실행하지 않은 DB
    res = client.post(f"/admin/imports/{import_id}/unpublish", headers=headers)
    assert res.status_code == 503 and "0010" in res.json()["detail"]
    env["store"].unpublish_error = StoreError("race", "KK003")  # 그 사이 다른 사람이 먼저 취소함
    assert client.post(f"/admin/imports/{import_id}/unpublish", headers=headers).status_code == 409
    assert env["store"].rows[import_id]["status"] == "published"  # 실패하면 아무것도 바뀌지 않는다


def test_path_label_and_status_survive_unpublish_and_republish(env, headers):
    """공개 취소 뒤 다시 공개해도 초안의 택한 길·근황이 그대로 공개 행에 들어간다."""
    import_id = _published(env, headers)
    first = {p["id"]: (p["path_label"], p["status_at_interview"]) for p in env["store"].published[0]["people"]}
    assert first["p-momo"] == ("쉬어 가며 진로를 정한 길", "여행 · 진로 탐색")
    assert client.post(f"/admin/imports/{import_id}/unpublish", headers=headers).status_code == 200
    detail = client.get(f"/admin/imports/{import_id}", headers=headers).json()
    cha = next(p for p in detail["draft"]["people"] if p["ref"] == "S2")
    assert (cha["path_label"], cha["status_at_interview"]) == ("바로 개발자로 취업한 길", "스타트업 개발자")
    draft = {**detail["draft"], "pii_checked": True}
    assert client.put(f"/admin/imports/{import_id}/draft", json=draft, headers=headers).status_code == 200
    assert client.post(f"/admin/imports/{import_id}/publish", headers=headers).status_code == 200
    again = {p["id"]: (p["path_label"], p["status_at_interview"]) for p in env["store"].published[0]["people"]}
    assert again == first


def test_publish_is_blocked_without_status(env, headers):
    [import_id] = upload(headers)
    draft = confirmed_draft(headers, import_id)
    next(p for p in draft["people"] if p["ref"] == "S3").update({"link": "existing", "person_id": "p-momo"})
    next(p for p in draft["people"] if p["ref"] == "S2")["status_at_interview"] = ""
    assert client.put(f"/admin/imports/{import_id}/draft", json=draft, headers=headers).status_code == 200
    res = client.post(f"/admin/imports/{import_id}/publish", headers=headers)
    assert res.status_code == 422 and "근황" in res.json()["detail"]
