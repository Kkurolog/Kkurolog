"""
인터뷰 넣기: 초안(draft)과 API 요청·응답 형식. 프론트는 frontend/src/lib/adminApi.ts 에 같은 모양의 타입을 둔다.

초안 = AI 가 만든 결과 + 관리자가 고친 내용. import_files.draft 칸에 JSON 으로 통째로 저장한다.
  source : 글 정보 (제목, 인터뷰/에세이, 날짜, 공개 등급)
  people : 원문에서 말한 사람 (졸업생 / 인터뷰어 / 그 밖의 사람). 졸업생만 조각을 가진다
  chunks : 조각 (질문 + 답변 원문 + 주제 태그)
  pii    : 개인정보로 보이는 부분 (AI + 규칙). 관리자가 확인했다고 눌러야(pii_checked) 공개할 수 있다
  prep   : 올릴 때 자동으로 한 정리 기록 (형식, 뺀 맞장구 수, 받아쓰기 교정). 서버가 채우고 화면은 보기만 한다
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.ingest.tags import FIELD_TAGS, PATH_TAGS, TOPIC_TAGS
from app.ingest.scan import Finding, ScanState
from app.ingest.transcript import PrepReport
from app.ingest.upload_meta import UploadMeta
from app.ingest.usage import UsageLine, UsageSummary

PERSON_ID_PATTERN = r"^p-[a-z0-9][a-z0-9-]{0,60}$"
IMPORT_ID_PATTERN = r"^imp-\d{8}-[0-9a-f]{6}$"

MAX_FILES = 20  # 한 번에 올릴 수 있는 파일 수
MAX_FILE_CHARS = 100_000  # 파일 하나의 최대 글자 수 (AI 가 한 번에 읽을 수 있게)

Role = Literal["alumni", "interviewer", "other"]
# scanning(AI 가 가릴 곳을 찾는 중) → cleaning(사람이 원문 확인 중) → analyzing(조각 나누는 중) → review → published
# scanning·cleaning 은 IMPORT_SCAN_STAGE=true 일 때만 거친다 (app/ingest/scan.py)
Status = Literal["scanning", "cleaning", "analyzing", "review", "published", "failed"]


def _known(values: list[str], allowed: dict[str, str]) -> list[str]:
    """아는 태그만, 겹치지 않게 (순서 유지)."""
    return [v for v in dict.fromkeys(values) if v in allowed]


def _clean_list(values: list[str]) -> list[str]:
    return [v.strip() for v in dict.fromkeys(values) if v and v.strip()]


# ---------------------------------------------------------------- 초안
class DraftSource(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    source_type: Literal["졸업생 인터뷰", "졸업생 에세이"] = "졸업생 인터뷰"
    published_at: str | None = Field(None, description="인터뷰·글 날짜 YYYY-MM-DD (모르면 null)")
    visibility: Literal["L1", "L2", "L3"] = "L1"  # 확실하지 않으면 L1 (docs/DATA.md 2장)

    @field_validator("published_at")
    @classmethod
    def _date(cls, value: str | None) -> str | None:
        if not value:
            return None
        try:
            datetime.strptime(value, "%Y-%m-%d")
        except ValueError:
            raise ValueError("날짜는 YYYY-MM-DD 로 적어 주세요.") from None
        return value


class DraftPerson(BaseModel):
    ref: str = Field(..., min_length=1, max_length=20)  # 초안 안에서 쓰는 이름표 (S1, S2 …)
    label: str = Field("", max_length=100)  # 원문에서 이 사람을 부르는 표시 (예: "차슈", "Q") — 실명일 수 있다
    role: Role = "alumni"
    link: Literal["new", "existing"] = "new"  # 새 인물로 추가 / DB 에 있는 인물에 연결
    person_id: str = Field("", max_length=64)
    nickname: str = Field("", max_length=50)
    real_name: str = Field("", max_length=50)  # DB 에만 두고 화면·검색 결과에 내보내지 않는다
    path_summary: str = Field("", max_length=300)
    # 선배 카드에 그대로 보이는 말 (규칙: app/ingest/card_labels.py). 졸업생만 쓴다
    path_label: str = Field("", max_length=40)  # 택한 길 (인물마다)
    # '있는 인물에 연결'일 때만 뜻이 있다: 이 인터뷰 내용으로 인물 정보를 갱신한다 (최신 인터뷰일 때).
    #   켜면: 택한 길·진로 경로 한 줄은 이 초안의 값으로 바꾸고, 진로·분야 태그·상세·기관은 기존 값에 합친다. 별명·실명은 그대로.
    #   끄면: 인물 정보는 그대로 두고 이 글만 연결한다 (택한 길이 아직 없는 인물이면 그것만 채운다).
    update_person: bool = False
    status_at_interview: str = Field("", max_length=40)  # 인터뷰 당시 근황 (이 글에서 이 사람)
    career_paths: list[str] = Field(default_factory=list)
    path_detail: list[str] = Field(default_factory=list)
    career_fields: list[str] = Field(default_factory=list)
    field_detail: list[str] = Field(default_factory=list)
    organizations: list[str] = Field(default_factory=list)
    ai_career_paths: list[str] = Field(default_factory=list)  # AI 가 처음 추천한 태그 (화면의 'AI 추천' 표시용)
    ai_career_fields: list[str] = Field(default_factory=list)
    confirmed: bool = False

    @field_validator("career_paths", "ai_career_paths")
    @classmethod
    def _paths(cls, value: list[str]) -> list[str]:
        return _known(value, PATH_TAGS)

    @field_validator("career_fields", "ai_career_fields")
    @classmethod
    def _fields(cls, value: list[str]) -> list[str]:
        return _known(value, FIELD_TAGS)

    @field_validator("path_detail", "field_detail", "organizations")
    @classmethod
    def _lists(cls, value: list[str]) -> list[str]:
        return _clean_list(value)


class DraftChunk(BaseModel):
    key: str = Field(..., min_length=1, max_length=20)  # 초안 안에서 쓰는 이름표 (c01, c02 …)
    speaker: str = Field(..., max_length=20)  # DraftPerson.ref
    question: str = Field("", max_length=2000)
    content: str = Field("", max_length=5000)
    lines: list[int] = Field(default_factory=list)  # 원문에서의 줄 번호 [시작, 끝] (화면 표시용)
    topics: list[str] = Field(default_factory=list)
    topic_detail: list[str] = Field(default_factory=list)
    ai_topics: list[str] = Field(default_factory=list)
    confirmed: bool = False

    @field_validator("topics", "ai_topics")
    @classmethod
    def _topics(cls, value: list[str]) -> list[str]:
        return _known(value, TOPIC_TAGS)

    @field_validator("topic_detail")
    @classmethod
    def _detail(cls, value: list[str]) -> list[str]:
        return _clean_list(value)


class PiiFlag(BaseModel):
    line: int  # 원문 줄 번호 (1부터)
    text: str = Field(..., max_length=200)  # 의심되는 글자
    kind: Literal["name", "school", "phone", "email", "address", "other"] = "other"
    by: Literal["ai", "rule"] = "ai"


class ImportDraft(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    source: DraftSource
    people: list[DraftPerson] = Field(default_factory=list, max_length=30)
    chunks: list[DraftChunk] = Field(default_factory=list, max_length=400)
    pii: list[PiiFlag] = Field(default_factory=list, max_length=500)
    pii_checked: bool = False  # 관리자가 개인정보 의심 부분을 모두 확인했다
    model: str = ""  # 초안을 만든 AI 모델
    note: str | None = None  # AI 가 남긴 메모 (예: "앞쪽 편집자 소개는 조각에서 뺐어요")
    prep: PrepReport | None = None  # 올릴 때 자동으로 한 정리 기록 (app/ingest/transcript.py). 화면에서 고칠 수 없다

    def alumni_refs(self) -> set[str]:
        return {p.ref for p in self.people if p.role == "alumni"}

    def summary(self) -> dict:
        """목록 화면에 보여줄 개수 (import_files.summary)."""
        alumni = self.alumni_refs()
        chunks = [c for c in self.chunks if c.speaker in alumni]
        return {
            "people": len(alumni),
            "chunks": len(chunks),
            "confirmed": sum(1 for c in chunks if c.confirmed),
            "pii": len(self.pii),
        }


# ---------------------------------------------------------------- API
class UploadedText(BaseModel):
    filename: str = Field(..., min_length=1, max_length=200)
    text: str = Field(..., min_length=1, max_length=MAX_FILE_CHARS)
    # 올리기 화면에서 입력한 머리말 값 (app/ingest/upload_meta.py). 있으면 서버가 머리말을 만들어 붙인다. 없으면 지금처럼
    meta: UploadMeta | None = None


class UploadRequest(BaseModel):
    files: list[UploadedText] = Field(..., min_length=1, max_length=MAX_FILES)


class ImportItem(BaseModel):
    """목록 한 줄 (원문·초안 없이)."""

    id: str
    filename: str
    status: Status
    error: str | None = None
    summary: dict | None = None
    source_id: str | None = None
    created_at: datetime
    updated_at: datetime
    analyzed_at: datetime | None = None
    published_at: datetime | None = None
    usage: UsageSummary | None = None  # AI·임베딩 사용량 합계와 어림 비용 (app/ingest/usage.py). 기록이 없으면 None


class ImportPage(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[ImportItem]


class ImportDetail(BaseModel):
    item: ImportItem
    raw_text: str  # 공개한 뒤에는 "" (원문을 지운다)
    draft: ImportDraft | None
    scan: ScanState | None = None  # cleaning 상태일 때만: 찾은 곳과 사람이 고른 처리
    usage: list[UsageLine] = Field(default_factory=list)  # AI·임베딩을 부른 기록 (부를 때마다 한 줄, 어림 비용 포함)


class ScanUpdate(BaseModel):
    """원문 확인 화면에서 저장하는 값 (찾은 곳 전체를 통째로 보낸다. 사람이 더한 곳 포함)."""

    findings: list[Finding] = Field(default_factory=list, max_length=300)
    header_ack: bool = False


class ScanResult(BaseModel):
    scan: ScanState
    problems: list[str]  # 확정하기 전에 남은 할 일 (비어 있어야 확정할 수 있다)
    cleaned_text: str  # 지금까지 고른 처리를 적용하면 원문이 어떻게 되는지 (미리 보기)


class UnpublishResult(BaseModel):
    """공개 취소 결과: 지운 개수. 파일은 '검토 필요'로 돌아간다."""

    source_id: str
    chunks: int = 0  # 지운 조각 수
    people: int = 0  # 지운 인물 수 (이 공개가 새로 만들었고 다른 데 쓰이지 않는 인물만)
    sources: int = 0  # 지운 글 수 (0 또는 1)


class PersonOption(BaseModel):
    """'DB 에 있는 인물에 연결'할 때 고르는 목록 (실명 없음)."""

    id: str
    nickname: str
    path_summary: str | None = None
    career_paths: list[str] = Field(default_factory=list)
    career_fields: list[str] = Field(default_factory=list)
    path_label: str | None = None  # 이미 정해진 택한 길 (없으면 null)
    as_of_date: str | None = None  # 인물 정보 기준일 (가장 최근에 정보를 갱신한 글의 날짜). 새 글이 이보다 최신이면 갱신을 권한다
    path_detail: list[str] = Field(default_factory=list)
    field_detail: list[str] = Field(default_factory=list)
    organizations: list[str] = Field(default_factory=list)  # 근황·택한 길에 넣으면 안 되는 이름 검사용 (화면에 보여 주지 않는다)
    exit_year: int | None = None  # 엑시트 연도 (0013_people_exit_year.sql). 모르면 null
    source_count: int = 0  # 이 인물에 연결된 글 수
    chunk_count: int = 0  # 이 인물의 공개된 조각 수 (멘토 추가 창에서 많은 순으로 보여 준다)


class PublishResult(BaseModel):
    source_id: str
    people: int
    chunks: int


def valid_person_id(value: str) -> bool:
    return bool(re.fullmatch(PERSON_ID_PATTERN, value))
