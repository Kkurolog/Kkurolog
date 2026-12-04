"""
관리자 '인터뷰 넣기' API (/admin/imports/*). 모든 주소에 관리자 로그인 표가 필요하다 (auth.require_admin).
흐름과 테이블: supabase/migrations/0004_imports.sql, 코드: app/ingest/

| 주소                                  | 하는 일                                                         |
| POST   /admin/imports                | txt 여러 개 올리기 → 받아쓰기 대본은 한 가지 모양으로 바꿔 저장, 뒤에서 AI 분석 시작 |
| GET    /admin/imports                | 올린 파일 목록 (최신순, 20개씩. 원문·초안 없이)                          |
| GET    /admin/imports/people         | '있는 인물에 연결'할 때 고르는 인물 목록 (실명 없음)                      |
| GET    /admin/imports/{id}           | 파일 하나: 원문 + 초안                                             |
| PUT    /admin/imports/{id}/draft     | 검토 화면에서 고친 초안 저장                                         |
| POST   /admin/imports/{id}/analyze   | AI 분석 다시 하기 (지금 초안은 버려진다)                               |
| GET    /admin/imports/{id}/scan      | (원문 확인) 찾은 곳 + 남은 할 일 + 처리 미리 보기                         |
| PUT    /admin/imports/{id}/scan      | (원문 확인) 찾은 곳마다 고른 처리 저장                                 |
| POST   /admin/imports/{id}/scan/confirm | (원문 확인) 확정: 처리한 대로 원문을 고치고 조각 나누기 시작          |
| POST   /admin/imports/{id}/scan/rerun | (원문 확인) 다시 훑기 (고른 처리는 버려진다)                          |
| POST   /admin/imports/{id}/republish | 수정: 공개한 글을 내리지 않고 고친 초안으로 바로 바꿔 공개 (한 트랜잭션, 임베딩 다시)   |
| POST   /admin/imports/{id}/publish   | 공개: 검사 → 임베딩 → sources·people·chunks 에 한 번에 넣기, 원문 지움     |
| POST   /admin/imports/{id}/unpublish | 공개 취소: 공개한 조각·글을 지우고 '검토 필요'로 되돌림 (이미 나간 답변은 못 되돌림)     |
| DELETE /admin/imports/{id}           | 파일 지우기 (공개한 데이터는 그대로)                                    |

필요한 환경변수: SUPABASE_URL, SUPABASE_KEY (저장), ANTHROPIC_API_KEY (분석), OPENAI_API_KEY (공개할 때 임베딩).
원문·학생·졸업생 개인정보는 로그에 남기지 않는다.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response

from app.admin.auth import require_admin
from app.ingest import store as store_module
from app.ingest import scan as scanlib
from app.ingest import text as textlib
from app.ingest import transcript
from app.ingest import upload_meta
from app.ingest import usage as usagelib
from app.ingest.analyzer import Analyzer, AnalyzeError, ClaudeAnalyzer
from app.ingest.draft import build_draft, build_rows, publish_problems
from app.ingest.models import (
    IMPORT_ID_PATTERN,
    ImportDetail,
    ImportDraft,
    ImportItem,
    ImportPage,
    PersonOption,
    PublishResult,
    ScanResult,
    ScanUpdate,
    UnpublishResult,
    UploadRequest,
)
from app.ingest.scan import ScanError, Scanner, ScanState
from app.ingest.store import ImportNotConfigured
from app.ingest import mentor_draft as mentorlib
from app.ingest.mentor_draft import DraftUsage, MentorDraftError, MentorDraftResult, MentorHints
from app.ingest.usage import price_of
from app.ingest.transcript import PrepReport
from app.mail.store import StoreError
from app.rag.config import RagSettings

logger = logging.getLogger("uvicorn.error")

router = APIRouter(prefix="/admin/imports", tags=["admin-imports"], dependencies=[Depends(require_admin)])

KST = timezone(timedelta(hours=9))
STALE_ANALYSIS = timedelta(minutes=15)  # '분석 중'이 이보다 오래되면 서버가 재시작된 것으로 보고 다시 분석할 수 있게 한다
UNAVAILABLE = "데이터를 불러오지 못했어요. 잠시 후 다시 시도해 주세요."


# ---------------------------------------------------------------- 바꿔 끼울 수 있는 부분 (테스트는 가짜를 넣는다)
def get_analyzer() -> Analyzer:
    if not os.getenv("ANTHROPIC_API_KEY", "").strip():
        raise ImportNotConfigured("빠진 환경변수: ANTHROPIC_API_KEY")
    settings = RagSettings.from_env()
    try:
        return ClaudeAnalyzer(settings.import_model, timeout=settings.import_timeout_seconds)
    except ImportError:
        raise ImportNotConfigured("requirements-rag.txt 패키지(anthropic)가 설치되지 않았어요") from None


def get_mentor_writer() -> mentorlib.ClaudeMentorWriter:
    if not os.getenv("ANTHROPIC_API_KEY", "").strip():
        raise ImportNotConfigured("빠진 환경변수: ANTHROPIC_API_KEY")
    try:
        return mentorlib.ClaudeMentorWriter(RagSettings.from_env().mentor_draft_model)
    except ImportError:
        raise ImportNotConfigured("requirements-rag.txt 패키지(anthropic)가 설치되지 않았어요") from None


def scan_stage_enabled() -> bool:
    """IMPORT_SCAN_STAGE=true 면 조각을 나누기 전에 '훑기 → 원문 확인' 단계를 거친다 (기본 꺼짐).
    켜기 전에 supabase/migrations/0008_import_scan.sql 을 실행하고, 원문 확인 화면이 있는 frontend 를 배포해야 한다."""
    return os.getenv("IMPORT_SCAN_STAGE", "").strip().lower() in ("1", "true", "yes", "on")


def get_scanner() -> Scanner:
    if not os.getenv("ANTHROPIC_API_KEY", "").strip():
        raise ImportNotConfigured("빠진 환경변수: ANTHROPIC_API_KEY")
    settings = RagSettings.from_env()
    try:
        return scanlib.ClaudeScanner(settings.import_model, timeout=settings.import_timeout_seconds)
    except ImportError:
        raise ImportNotConfigured("requirements-rag.txt 패키지(anthropic)가 설치되지 않았어요") from None


def get_embedder():
    if not os.getenv("OPENAI_API_KEY", "").strip():
        raise ImportNotConfigured("빠진 환경변수: OPENAI_API_KEY")
    settings = RagSettings.from_env()
    try:
        from app.rag.embedding import OpenAIEmbedder

        return OpenAIEmbedder(settings.embedding_model, timeout=60), settings.embedding_model
    except ImportError:
        raise ImportNotConfigured("requirements-rag.txt 패키지(openai)가 설치되지 않았어요") from None


def now() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- 공통
def _not_configured(err: ImportNotConfigured) -> HTTPException:
    logger.error("인터뷰 넣기: %s", err)
    return HTTPException(status_code=503, detail=f"인터뷰 넣기 기능 설정이 빠져 있어요. ({err})")


def _store():
    try:
        return store_module.get_store()
    except ImportNotConfigured as err:
        raise _not_configured(err) from None


def _store_error(err: StoreError) -> HTTPException:
    logger.error("인터뷰 넣기 Supabase 오류: %s", err)
    return HTTPException(status_code=502, detail=UNAVAILABLE)


def _item(row: dict) -> ImportItem:
    values = {k: row.get(k) for k in ImportItem.model_fields}
    if "people" not in (values.get("summary") or {}):
        values["summary"] = None  # 분석 전에는 summary 칸에 정리 기록(prep)만 들어 있다 → 목록에는 내보내지 않는다
    values["usage"] = usagelib.summarize(row.get("usage"))  # AI 사용량 합계 (0009 전 DB면 None)
    return ImportItem(**values)


def _record_usage(store, import_id: str, step: str, model: str, input_tokens: int, output_tokens: int = 0) -> None:
    """AI·임베딩을 한 번 부른 기록을 import_files.usage 에 한 줄 더한다 (app/ingest/usage.py).
    기록 실패가 업로드·분석·공개를 막으면 안 된다: 어떤 오류도 로그만 남긴다.
    usage 칸이 없는 DB(0009 실행 전)에서는 건너뛴다."""
    if not (input_tokens or output_tokens):
        return
    try:
        row = store.get_import(import_id)
        if not row or "usage" not in row:
            return
        entry = usagelib.UsageEntry(step=step, model=model, input_tokens=input_tokens, output_tokens=output_tokens, at=now())
        store.update_import(import_id, {"usage": [*(row.get("usage") or []), entry.model_dump(mode="json")]})
    except Exception as err:
        logger.error("인터뷰 넣기 사용량 기록 실패 (%s): %s", import_id, type(err).__name__)


def _record_ai_usage(store, import_id: str, step: str, worker) -> None:
    """훑기·분석을 부른 뒤: worker.last_usage(마지막 호출의 토큰 수)를 남긴다. 테스트용 가짜에는 없을 수 있다."""
    usage = getattr(worker, "last_usage", None)
    if usage is not None:
        _record_usage(store, import_id, step, usage.model or getattr(worker, "model", ""), usage.input_tokens, usage.output_tokens)


def _get_row(store, import_id: str) -> dict:
    if not re.fullmatch(IMPORT_ID_PATTERN, import_id):
        raise HTTPException(status_code=404, detail="파일을 찾을 수 없어요.")
    try:
        row = store.get_import(import_id)
    except StoreError as err:
        raise _store_error(err) from None
    if not row:
        raise HTTPException(status_code=404, detail="파일을 찾을 수 없어요.")
    return row


def _new_id(today: str) -> str:
    return f"imp-{today}-{secrets.token_hex(3)}"


def _iso(value: datetime) -> str:
    return value.isoformat()


# ---------------------------------------------------------------- 훑기 (뒤에서 실행)
def run_scan(import_ids: list[str]) -> None:
    """파일마다 AI 가 가리거나 빼야 할 곳을 찾는다 → scan 저장, 상태 cleaning. 조각은 아직 만들지 않는다."""
    try:
        store = store_module.get_store()
        scanner = get_scanner()
    except ImportNotConfigured as err:
        logger.error("인터뷰 훑기를 시작하지 못함: %s", err)
        return
    for import_id in import_ids:
        try:
            row = store.get_import(import_id)
            if not row or row.get("status") != "scanning":
                continue
            lines = textlib.lines_of(row.get("raw_text") or "")
            try:
                ai_scan = scanner.scan(row["filename"], lines)
            finally:
                _record_ai_usage(store, import_id, "scan", scanner)  # 실패한 호출도 비용이 든다
            state = scanlib.build_state(lines, ai_scan, scanner.model)
            store.update_import(import_id, {"status": "cleaning", "scan": state.model_dump(mode="json"),
                                            "error": None, "updated_at": _iso(now())})
        except ScanError as err:
            _mark_failed(store, import_id, str(err))
        except StoreError as err:
            logger.error("인터뷰 훑기 저장 실패 (%s): %s", import_id, err)
        except Exception as err:
            logger.error("인터뷰 훑기 실패 (%s): %s", import_id, type(err).__name__)
            _mark_failed(store, import_id, "훑다가 문제가 생겼어요. '다시 훑기'를 눌러 주세요.")


def _needs_scan(row: dict) -> bool:
    """이 파일이 아직 '원문 확인'을 끝내지 않았는가 (훑기 단계가 켜져 있을 때만 뜻이 있다)."""
    prep = _prep_of(row)
    return scan_stage_enabled() and not row.get("draft") and (prep is None or prep.cleaned is None)


def _scan_result(row: dict, state: ScanState) -> ScanResult:
    lines = textlib.lines_of(row.get("raw_text") or "")
    prep = _prep_of(row)
    cleaned, _ = scanlib.apply(lines, state.findings, carry_labels=bool(prep and prep.format != "plain"))
    return ScanResult(scan=state, problems=scanlib.problems(lines, state, prep.header if prep else {}),
                      cleaned_text="\n".join(cleaned))


def _cleaning_row(store, import_id: str) -> tuple[dict, ScanState]:
    row = _get_row(store, import_id)
    if row["status"] != "cleaning":
        raise HTTPException(status_code=409, detail="원문 확인 중인 파일만 할 수 있어요.")
    return row, ScanState.model_validate(row.get("scan") or {})


# ---------------------------------------------------------------- 분석 (뒤에서 실행)
def run_analysis(import_ids: list[str]) -> None:
    """파일마다 AI 분석 → 초안 저장. 한 파일이 실패해도 다음 파일은 계속한다."""
    try:
        store = store_module.get_store()
        analyzer = get_analyzer()
    except ImportNotConfigured as err:
        logger.error("인터뷰 분석을 시작하지 못함: %s", err)
        return
    for import_id in import_ids:
        try:
            row = store.get_import(import_id)
            if not row or row.get("status") != "analyzing":
                continue
            lines = textlib.lines_of(row.get("raw_text") or "")
            try:
                ai = analyzer.analyze(row["filename"], lines)
            finally:
                _record_ai_usage(store, import_id, "analysis", analyzer)  # 실패한 호출도 비용이 든다
            draft = build_draft(lines, ai, filename=row["filename"], id_suffix=import_id[len("imp-"):], model=analyzer.model)
            draft.prep = _prep_of(row)
            _apply_header(draft)
            store.update_import(import_id, {
                "status": "review", "draft": draft.model_dump(mode="json"), "summary": draft.summary(),
                "error": None, "analyzed_at": _iso(now()), "updated_at": _iso(now()),
            })
        except AnalyzeError as err:
            _mark_failed(store, import_id, str(err))
        except StoreError as err:
            logger.error("인터뷰 분석 저장 실패 (%s): %s", import_id, err)
        except Exception as err:  # 예상 못 한 오류도 '분석 중'에 멈춰 있지 않게
            logger.error("인터뷰 분석 실패 (%s): %s", import_id, type(err).__name__)
            _mark_failed(store, import_id, "분석하다 문제가 생겼어요. '다시 분석'을 눌러 주세요.")


def _prep_of(row: dict) -> PrepReport | None:
    """올릴 때 남긴 정리 기록. 분석 전에는 summary.prep 에, 분석 뒤에는 draft.prep 에 있다."""
    for holder in (row.get("draft"), row.get("summary")):
        prep = (holder or {}).get("prep")
        if prep:
            try:
                return PrepReport.model_validate(prep)
            except ValueError:
                return None
    return None


def _apply_header(draft: ImportDraft) -> None:
    """머리말(사람이 적은 값)에 날짜·공개 등급이 있으면 AI 추측 대신 그 값을 쓴다. 틀린 값이면 건드리지 않는다."""
    header = draft.prep.header if draft.prep else {}
    date = header.get("date", "").replace(".", "-").replace("/", "-").strip()
    if date:
        try:
            draft.source.published_at = datetime.strptime(date, "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError:
            pass
    level = header.get("visibility", "").strip().upper()[:2]
    if level in ("L1", "L2", "L3"):
        draft.source.visibility = level  # type: ignore[assignment]
    title = header.get("title", "").strip()
    if title:
        draft.source.title = title[:200]  # 사람이 정한 제목이 AI 가 지은 제목보다 먼저


def _mark_failed(store, import_id: str, message: str) -> None:
    try:
        store.update_import(import_id, {"status": "failed", "error": message, "updated_at": _iso(now())})
    except StoreError as err:
        logger.error("인터뷰 분석 실패 기록 못 함 (%s): %s", import_id, err)


# ---------------------------------------------------------------- API
@router.post("", response_model=list[ImportItem], status_code=201)
def upload(body: UploadRequest, background: BackgroundTasks) -> list[ImportItem]:
    store = _store()
    try:
        get_analyzer()  # 분석할 수 없는 상태면 저장하기 전에 알린다
    except ImportNotConfigured as err:
        raise _not_configured(err) from None

    today = now().astimezone(KST).strftime("%Y%m%d")
    rows = []
    for f in body.files:
        if not textlib.normalize(f.text).strip():
            raise HTTPException(status_code=422, detail=f"{f.filename}: 내용이 비어 있어요.")
        text = f.text
        filename = f.filename.strip()[:200]
        if f.meta is not None:
            # 올리기 화면에서 입력한 값으로 머리말을 만들어 붙인다 (txt 에 있던 머리말은 뗀다). 그 뒤는 같다
            wrong = upload_meta.problem(f.meta)
            if wrong:
                raise HTTPException(status_code=422, detail=f"{f.filename}: {wrong}")
            text = upload_meta.apply(text, f.meta)
            if f.meta.title.strip():
                # 관리자 목록의 파일 이름도 고친 제목으로 (원래 파일 이름에 실명이 있어도 DB 에 남지 않게)
                ext = ".txt" if filename.lower().endswith(".txt") else ""
                filename = (f.meta.title.strip() + ext)[:200]
        # 받아쓰기 대본이면 한 가지 모양으로 바꾼다 (맞장구 빼기·받아쓰기 교정 포함). 줄 번호는 바꾼 뒤 글 기준
        std = transcript.standardize(text)
        if not std.text.strip():
            raise HTTPException(status_code=422, detail=f"{f.filename}: 맞장구 말고는 내용이 없어요.")
        rows.append({"id": _new_id(today), "filename": filename,
                     "status": "scanning" if scan_stage_enabled() else "analyzing", "raw_text": std.text,
                     "summary": {"prep": std.report.model_dump(mode="json")}})
    try:
        saved = store.insert_imports(rows)
    except StoreError as err:
        raise _store_error(err) from None
    background.add_task(run_scan if scan_stage_enabled() else run_analysis, [r["id"] for r in rows])
    return [_item(r) for r in saved]


@router.get("", response_model=ImportPage)
def list_imports(page: int = Query(default=1, ge=1), page_size: int = Query(default=20, ge=1, le=100)) -> ImportPage:
    store = _store()
    try:
        rows, total = store.list_imports((page - 1) * page_size, page_size)
    except StoreError as err:
        raise _store_error(err) from None
    return ImportPage(total=total, page=page, page_size=page_size, items=[_item(r) for r in rows])


@router.get("/people", response_model=list[PersonOption])
def people() -> list[PersonOption]:
    store = _store()
    try:
        rows = store.list_people()
    except StoreError as err:
        raise _store_error(err) from None
    try:
        counts = store.count_chunks_by_person()
    except StoreError:  # 개수는 순서를 정하는 데만 쓴다. 못 읽어도 목록은 준다
        logger.warning("인물별 조각 수를 읽지 못했어요. 0으로 보냅니다.")
        counts = {}
    return [PersonOption(id=r["id"], nickname=r.get("nickname") or "", path_summary=r.get("path_summary"),
                         career_paths=r.get("career_paths") or [], career_fields=r.get("career_fields") or [],
                         path_label=r.get("path_label"), organizations=r.get("organizations") or [],
                         as_of_date=str(r["as_of_date"])[:10] if r.get("as_of_date") else None,
                         path_detail=r.get("path_detail") or [], field_detail=r.get("field_detail") or [],
                         exit_year=r.get("exit_year"), source_count=len(r.get("source_ids") or []),
                         chunk_count=counts.get(r["id"], 0))
            for r in rows]


def _person_and_chunks(person_id: str) -> tuple[object, dict, list[dict]]:
    store = _store()
    try:
        person = next((p for p in store.list_people() if p["id"] == person_id), None)
        if person is None:
            raise HTTPException(status_code=404, detail="인물을 찾지 못했어요.")
        return store, person, store.person_chunks(person_id)
    except StoreError as err:
        raise _store_error(err) from None


@router.get("/people/{person_id}/mentor-hints", response_model=MentorHints)
def mentor_hints(person_id: str) -> MentorHints:
    """멘토 추가 창: 인물을 골랐을 때 미리 채울 태그·주제와, 학생 화면에 보일 근황 (AI 없음, 무료)."""
    store, person, chunks = _person_and_chunks(person_id)
    return mentorlib.build_hints(person, chunks, store.person_statuses(person_id))


@router.post("/people/{person_id}/mentor-draft", response_model=MentorDraftResult)
def mentor_draft(person_id: str) -> MentorDraftResult:
    """멘토 추가 창의 'AI로 초안 만들기': 그 인물의 조각을 읽고 경험 요약·주제 초안을 쓴다 (유료, 누를 때마다 1번).
    아무것도 저장하지 않는다. 관리자가 창에서 확인하고 저장해야 쓰인다."""
    _, person, chunks = _person_and_chunks(person_id)
    if not chunks:
        raise HTTPException(status_code=409, detail="이 인물은 공개된 인터뷰 조각이 없어 초안을 만들 수 없어요.")
    try:
        writer = get_mentor_writer()
    except ImportNotConfigured as err:
        raise _not_configured(err) from None
    usage = None
    try:
        draft = writer.draft(person, chunks)
    except MentorDraftError as err:
        raise HTTPException(status_code=502, detail=str(err)) from None
    finally:
        used = writer.last_usage
        if used is not None:
            price = price_of(used.model)
            cost = None if price is None else round((used.input_tokens * price[0] + used.output_tokens * price[1]) / 1_000_000, 4)
            usage = DraftUsage(model=used.model, input_tokens=used.input_tokens, output_tokens=used.output_tokens, cost_usd=cost)
            logger.info("멘토 초안: %s 조각 %s개, %s 입력 %s · 출력 %s 토큰", person_id, len(chunks), used.model, used.input_tokens, used.output_tokens)
    return MentorDraftResult(summary=draft.summary, topics=draft.topics, warnings=mentorlib.name_warnings(draft, person), usage=usage)


@router.get("/{import_id}", response_model=ImportDetail)
def detail(import_id: str) -> ImportDetail:
    row = _get_row(_store(), import_id)
    draft = ImportDraft.model_validate(row["draft"]) if row.get("draft") else None
    scan = ScanState.model_validate(row["scan"]) if row["status"] == "cleaning" and row.get("scan") else None
    return ImportDetail(item=_item(row), raw_text=row.get("raw_text") or "", draft=draft, scan=scan,
                        usage=usagelib.lines(row.get("usage")))


# ---------------------------------------------------------------- 원문 확인 (훑기 단계)
@router.get("/{import_id}/scan", response_model=ScanResult)
def get_scan(import_id: str) -> ScanResult:
    row, state = _cleaning_row(_store(), import_id)
    return _scan_result(row, state)


@router.put("/{import_id}/scan", response_model=ScanResult)
def save_scan(import_id: str, body: ScanUpdate) -> ScanResult:
    """찾은 곳 전체를 받는다 (사람이 더하거나 뺀 것 포함). 줄 번호·이름표가 이상하면 저장하지 않는다."""
    store = _store()
    row, state = _cleaning_row(store, import_id)
    total = len(textlib.lines_of(row.get("raw_text") or ""))
    ids = [f.id for f in body.findings]
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=422, detail="찾은 곳 이름표가 겹쳐요. 새로고침한 뒤 다시 해 주세요.")
    if any(not (1 <= f.start <= f.end <= total) for f in body.findings):
        raise HTTPException(status_code=422, detail="줄 번호가 원문 범위를 벗어난 곳이 있어요.")
    state = state.model_copy(update={"findings": sorted(body.findings, key=lambda f: (f.start, f.end)),
                                     "header_ack": body.header_ack})
    try:
        store.update_import(import_id, {"scan": state.model_dump(mode="json"), "updated_at": _iso(now())})
    except StoreError as err:
        raise _store_error(err) from None
    return _scan_result(row, state)


@router.post("/{import_id}/scan/confirm", response_model=ImportItem)
def confirm_scan(import_id: str, background: BackgroundTasks) -> ImportItem:
    """확정: 고른 처리를 원문에 적용해 저장하고(되돌릴 수 없다), 그 글로 조각 나누기를 시작한다."""
    store = _store()
    row, state = _cleaning_row(store, import_id)
    result = _scan_result(row, state)
    if result.problems:
        more = f" (남은 할 일 {len(result.problems)}개)" if len(result.problems) > 1 else ""
        raise HTTPException(status_code=422, detail=result.problems[0] + more)
    try:
        get_analyzer()
    except ImportNotConfigured as err:
        raise _not_configured(err) from None
    lines = textlib.lines_of(row.get("raw_text") or "")
    prep = _prep_of(row) or PrepReport()
    _, prep.cleaned = scanlib.apply(lines, state.findings, carry_labels=prep.format != "plain")
    try:
        # 찾은 곳 목록(scan)에는 가린 글자가 들어 있으니 확정하면 지운다. 남기는 것은 개수(prep.cleaned)뿐이다
        saved = store.update_import(import_id, {
            "status": "analyzing", "raw_text": result.cleaned_text, "scan": None,
            "summary": {"prep": prep.model_dump(mode="json")}, "error": None, "updated_at": _iso(now())})
    except StoreError as err:
        raise _store_error(err) from None
    background.add_task(run_analysis, [import_id])
    return _item(saved or {**row, "status": "analyzing"})


@router.post("/{import_id}/scan/rerun", response_model=ImportItem)
def rerun_scan(import_id: str, background: BackgroundTasks) -> ImportItem:
    """다시 훑기. 원문 확인 중이거나, 원문 확인을 끝내기 전에 실패한 파일만. 고른 처리는 버려진다."""
    store = _store()
    row = _get_row(store, import_id)
    if not (row["status"] == "cleaning" or (row["status"] == "failed" and _needs_scan(row))):
        raise HTTPException(status_code=409, detail="원문 확인 전인 파일만 다시 훑을 수 있어요.")
    return _start_scan(store, row, background)


def _start_scan(store, row: dict, background: BackgroundTasks) -> ImportItem:
    try:
        get_scanner()
    except ImportNotConfigured as err:
        raise _not_configured(err) from None
    prep = _prep_of(row)
    try:
        saved = store.update_import(row["id"], {
            "status": "scanning", "scan": None, "draft": None, "error": None,
            "summary": {"prep": prep.model_dump(mode="json")} if prep else None, "updated_at": _iso(now())})
    except StoreError as err:
        raise _store_error(err) from None
    background.add_task(run_scan, [row["id"]])
    return _item(saved or {**row, "status": "scanning"})


@router.put("/{import_id}/draft", response_model=ImportDetail)
def save_draft(import_id: str, body: ImportDraft) -> ImportDetail:
    store = _store()
    row = _get_row(store, import_id)
    if row["status"] != "review":
        raise HTTPException(status_code=409, detail="검토 중인 파일만 고칠 수 있어요.")
    refs = [p.ref for p in body.people]
    keys = [c.key for c in body.chunks]
    if len(set(refs)) != len(refs) or len(set(keys)) != len(keys):
        raise HTTPException(status_code=422, detail="사람이나 조각 이름표가 겹쳐요. 새로고침한 뒤 다시 고쳐 주세요.")
    if any(c.speaker not in refs for c in body.chunks):
        raise HTTPException(status_code=422, detail="말한 사람이 없는 조각이 있어요.")
    body.prep = _prep_of(row)  # 정리 기록은 서버 것만 믿는다 (화면에서 바꿀 수 없다)
    try:
        saved = store.update_import(import_id, {
            "draft": body.model_dump(mode="json"), "summary": body.summary(), "updated_at": _iso(now())})
    except StoreError as err:
        raise _store_error(err) from None
    return ImportDetail(item=_item(saved or row), raw_text=row.get("raw_text") or "", draft=body)


@router.post("/{import_id}/analyze", response_model=ImportItem)
def reanalyze(import_id: str, background: BackgroundTasks) -> ImportItem:
    store = _store()
    row = _get_row(store, import_id)
    status = row["status"]
    if status == "published":
        raise HTTPException(status_code=409, detail="이미 공개한 파일이에요.")
    if status == "cleaning":
        raise HTTPException(status_code=409, detail="원문 확인을 먼저 끝내 주세요.")
    if not (row.get("raw_text") or "").strip():
        # 공개했다가 취소한 파일: 원문은 공개할 때 지웠다. 빈 글로 AI 를 부르지 않는다
        raise HTTPException(status_code=409, detail="원문이 없어서 다시 분석할 수 없어요. 조각을 직접 고치거나 파일을 다시 올려 주세요.")
    if status in ("analyzing", "scanning"):
        started = datetime.fromisoformat(str(row["updated_at"]).replace("Z", "+00:00"))
        if now() - started < STALE_ANALYSIS:
            raise HTTPException(status_code=409, detail="아직 분석 중이에요. 잠시 기다려 주세요.")
    if status == "scanning" or (status == "failed" and _needs_scan(row)):
        return _start_scan(store, row, background)  # 원문 확인을 끝내기 전이면 훑기부터 다시
    try:
        get_analyzer()
    except ImportNotConfigured as err:
        raise _not_configured(err) from None
    try:
        prep = _prep_of(row)  # 다시 분석해도 올릴 때의 정리 기록은 남긴다
        saved = store.update_import(import_id, {
            "status": "analyzing", "draft": None, "summary": {"prep": prep.model_dump(mode="json")} if prep else None,
            "error": None, "updated_at": _iso(now())})
    except StoreError as err:
        raise _store_error(err) from None
    background.add_task(run_analysis, [import_id])
    return _item(saved or {**row, "status": "analyzing"})


def _rows_to_publish(store, import_id: str, draft: ImportDraft, own_new_ids: set[str] | None = None) -> tuple[dict, list[dict], list[dict]]:
    """공개 전 검사 → 공개할 행 만들기 → 임베딩. 문제가 있으면 HTTPException (아무것도 저장하지 않는다).
    own_new_ids: 이 파일이 지난 공개 때 새로 만든 인물 ID ('수정'할 때). 그 인물은 '이미 있는 ID'로 보지 않는다."""
    try:
        existing = {p["id"]: p for p in store.list_people() if p["id"] not in (own_new_ids or set())}
    except StoreError as err:
        raise _store_error(err) from None
    problems = publish_problems(draft, set(existing), existing)
    if problems:
        more = f" (남은 할 일 {len(problems)}개)" if len(problems) > 1 else ""
        raise HTTPException(status_code=422, detail=problems[0] + more)

    source_id = "up-" + import_id[len("imp-"):]
    source, people_rows, chunk_rows = build_rows(source_id, draft, existing)
    try:
        embedder, model = get_embedder()
        try:
            vectors = embedder.embed([c["embed_text"] for c in chunk_rows])
        finally:
            _record_usage(store, import_id, "embedding", model, int(getattr(embedder, "last_tokens", 0) or 0))
    except ImportNotConfigured as err:
        raise _not_configured(err) from None
    except Exception as err:
        logger.error("인터뷰 공개: 임베딩 실패 %s", type(err).__name__)
        raise HTTPException(status_code=502, detail="임베딩을 만들지 못했어요. 아무것도 저장되지 않았어요. 잠시 후 다시 공개해 주세요.") from None
    if len(vectors) != len(chunk_rows):
        raise HTTPException(status_code=502, detail="임베딩 개수가 맞지 않아요. 다시 공개해 주세요.")
    for chunk, vector in zip(chunk_rows, vectors):
        chunk["embedding"] = "[" + ",".join(repr(float(x)) for x in vector) + "]"
        chunk["embedding_model"] = model
    return source, people_rows, chunk_rows


def _publish_error(err: StoreError) -> HTTPException:
    if err.code == "23505":
        return HTTPException(status_code=409, detail="같은 ID가 이미 있어요. 인물 ID를 바꾸거나 '있는 인물에 연결'을 골라 주세요.")
    if err.code == "KK001":
        return HTTPException(status_code=409, detail="이미 공개했거나 분석 중인 파일이에요. 새로고침해 주세요.")
    if err.code == "KK002":
        return HTTPException(status_code=409, detail="연결할 인물을 찾을 수 없어요. 인물을 다시 골라 주세요.")
    return _store_error(err)


@router.post("/{import_id}/publish", response_model=PublishResult)
def publish(import_id: str) -> PublishResult:
    store = _store()
    row = _get_row(store, import_id)
    if row["status"] != "review" or not row.get("draft"):
        raise HTTPException(status_code=409, detail="검토 중인 파일만 공개할 수 있어요.")
    draft = ImportDraft.model_validate(row["draft"])
    source, people_rows, chunk_rows = _rows_to_publish(store, import_id, draft)
    try:
        result = store.publish(import_id, source, people_rows, chunk_rows)
    except StoreError as err:
        raise _publish_error(err) from None
    return PublishResult(source_id=result.get("source_id", source["id"]), people=result.get("people", len(people_rows)),
                         chunks=result.get("chunks", len(chunk_rows)))


@router.post("/{import_id}/republish", response_model=PublishResult)
def republish(import_id: str, body: ImportDraft) -> PublishResult:
    """수정: 공개한 글을 내리지 않고, 고친 초안으로 바로 바꿔 공개한다 (DB 함수 republish_import, 한 트랜잭션).
    검사나 임베딩에서 막히면 아무것도 바뀌지 않고 예전에 공개한 내용이 그대로 남는다. 임베딩을 다시 만든다 (유료, 조각 수만큼)."""
    store = _store()
    row = _get_row(store, import_id)
    if row["status"] != "published" or not row.get("draft"):
        raise HTTPException(status_code=409, detail="공개한 파일만 수정해서 다시 공개할 수 있어요. 새로고침해 주세요.")
    refs = [p.ref for p in body.people]
    keys = [c.key for c in body.chunks]
    if len(set(refs)) != len(refs) or len(set(keys)) != len(keys):
        raise HTTPException(status_code=422, detail="사람이나 조각 이름표가 겹쳐요. 새로고침한 뒤 다시 고쳐 주세요.")
    if any(c.speaker not in refs for c in body.chunks):
        raise HTTPException(status_code=422, detail="말한 사람이 없는 조각이 있어요.")
    body.prep = _prep_of(row)  # 정리 기록은 서버 것만 믿는다
    # 지난 공개 때 이 파일이 새로 만든 인물: 다시 공개할 때도 '새 인물'로 보낸다 (DB 함수가 줄이 남아 있으면 갱신으로 바꾼다)
    published = ImportDraft.model_validate(row["draft"])
    own_new_ids = {p.person_id for p in published.people if p.role == "alumni" and p.link == "new" and p.person_id}
    source, people_rows, chunk_rows = _rows_to_publish(store, import_id, body, own_new_ids)
    try:
        result = store.republish(import_id, source, people_rows, chunk_rows, body.model_dump(mode="json"), body.summary())
    except StoreError as err:
        if err.code == "PGRST202":  # 함수가 없다 = 0014_import_republish.sql 을 아직 실행하지 않았다
            raise HTTPException(status_code=503, detail="수정 기능이 아직 준비되지 않았어요 (DB 설정 0014 필요). 아무것도 바뀌지 않았어요.") from None
        if err.code == "KK003":
            raise HTTPException(status_code=409, detail="공개한 파일만 수정할 수 있어요. 새로고침해 주세요.") from None
        raise _publish_error(err) from None
    logger.info("인터뷰 수정 공개: %s (조각 %s개 → %s개)", import_id, result.get("removed_chunks", "?"), result.get("chunks", len(chunk_rows)))
    return PublishResult(source_id=result.get("source_id", source["id"]), people=result.get("people", len(people_rows)),
                         chunks=result.get("chunks", len(chunk_rows)))


@router.post("/{import_id}/unpublish", response_model=UnpublishResult)
def unpublish(import_id: str) -> UnpublishResult:
    """공개 취소: 이 파일이 공개한 조각·글을 지우고 파일을 '검토 필요'로 되돌린다 (DB 함수 unpublish_import, 한 트랜잭션).
    이미 학생에게 나간 답변(학생 브라우저의 대화, 질문 기록의 답변 글)은 되돌릴 수 없다."""
    store = _store()
    row = _get_row(store, import_id)
    if row["status"] != "published":
        raise HTTPException(status_code=409, detail="공개한 파일만 공개를 취소할 수 있어요.")
    try:
        result = store.unpublish(import_id)
    except StoreError as err:
        if err.code == "KK003":
            raise HTTPException(status_code=409, detail="공개한 파일만 공개를 취소할 수 있어요. 새로고침해 주세요.") from None
        if err.code == "PGRST202":  # 함수가 없다 = 0010_import_unpublish.sql 을 아직 실행하지 않았다
            raise HTTPException(status_code=503, detail="공개 취소 기능이 아직 준비되지 않았어요 (DB 설정 0010 필요).") from None
        raise _store_error(err) from None
    logger.info("인터뷰 공개 취소: %s (조각 %s개, 인물 %s명)", import_id, result.get("chunks", 0), result.get("people", 0))
    return UnpublishResult(source_id=result.get("source_id", "up-" + import_id[len("imp-"):]), chunks=result.get("chunks", 0),
                           people=result.get("people", 0), sources=result.get("sources", 0))


@router.delete("/{import_id}", status_code=204)
def delete(import_id: str) -> Response:
    store = _store()
    row = _get_row(store, import_id)
    try:
        store.delete_import(row["id"])
    except StoreError as err:
        raise _store_error(err) from None
    return Response(status_code=204)
