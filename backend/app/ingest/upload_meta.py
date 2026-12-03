"""
올리기 화면에서 파일마다 입력한 값(meta) → txt 맨 위 머리말.

관리자가 txt 에 머리말('---' 두 줄 사이)을 직접 쓰지 않아도 되게, 화면 입력 칸의 값으로 서버가 머리말을 만든다.
만든 머리말은 원문 맨 위에 붙이고, 그 뒤는 지금과 똑같이 transcript.standardize() 로 간다
(초안의 날짜·공개 등급, AI 지시문의 별명, 원문 확인의 '가려달라는요청' 안전장치가 모두 이 머리말을 읽는다).

- txt 에 이미 머리말이 있고 meta 도 오면: txt 머리말을 떼고 meta 로 만든 머리말을 쓴다 (화면이 txt 값으로 미리 채웠으니 meta 가 최종값).
  단, 화면에 없는 '화자' 줄은 txt 머리말의 것을 그대로 옮긴다.
- meta 가 없는 요청(옛 화면·스크립트)은 여기를 거치지 않는다 (지금과 똑같다).
- 칸 이름은 transcript.HEADER_KEYS 의 이름(인터뷰날짜·별명·공개등급·가려달라는요청·메모·화자)을 그대로 쓴다.
- 값에 실명·학교·회사 이름을 쓰지 말라고 화면이 안내한다 (머리말도 DB에 남는다).
- 제목(title): 화면은 파일 이름(.txt 뺀 것)을 기본값으로 채운다. 비어 있지 않으면 머리말 '제목' 줄이 되고,
  초안의 글 제목(AI 가 지은 제목 대신)과 관리자 목록의 파일 이름이 이 값이 된다 (admin/imports.py).
"""

from __future__ import annotations

import re
from datetime import date as date_type

from pydantic import BaseModel, ConfigDict

from app.ingest import text as textlib
from app.ingest.transcript import split_header

MAX_TITLE = 100
MAX_NICKNAME = 50
MAX_NOTE = 200
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_FORBIDDEN = ("\n", "\r", "#")  # 줄바꿈은 머리말 모양을 깨고, '#' 뒤는 머리말에서 설명으로 버려진다

MASK_VALUES = {"yes": "있음", "no": "없음", "unknown": "모름"}
DATE_UNKNOWN = "모름"


class UploadMeta(BaseModel):
    """파일 하나의 입력 칸 값. 형식 검사는 problem() 이 한다 (어느 칸이 틀렸는지 한국어로 알려 주려고)."""

    model_config = ConfigDict(extra="forbid")

    title: str = ""  # 글 제목. 비우면 지금처럼 (AI 가 지은 제목, 없으면 파일 이름)
    date: str | None = None  # YYYY-MM-DD
    date_unknown: bool = False
    nickname: str = ""
    visibility: str = ""  # L1 / L2 / L3
    mask_request: str = ""  # yes / no / unknown
    mask_note: str = ""
    memo: str = ""


def problem(meta: UploadMeta) -> str | None:
    """틀린 칸이 있으면 첫 문제를 한국어로 (파일 이름은 부르는 쪽이 붙인다). 없으면 None."""
    date = (meta.date or "").strip()
    if date and meta.date_unknown:
        return "인터뷰 날짜와 '모름'을 함께 고를 수 없어요."
    if not date and not meta.date_unknown:
        return "인터뷰 날짜를 고르거나 '모름'을 골라 주세요."
    if date:
        if not _DATE.match(date):
            return "인터뷰 날짜는 YYYY-MM-DD 모양이어야 해요."
        try:
            date_type.fromisoformat(date)
        except ValueError:
            return "인터뷰 날짜가 없는 날이에요."
    if meta.visibility not in ("L1", "L2", "L3"):
        return "공개 등급은 L1·L2·L3 중 하나여야 해요."
    if meta.mask_request not in MASK_VALUES:
        return "가려 달라는 요청을 있음·없음·모름 중에서 골라 주세요."
    for label, value, limit in (("제목", meta.title, MAX_TITLE), ("별명", meta.nickname, MAX_NICKNAME), ("가려 달라는 요청 메모", meta.mask_note, MAX_NOTE),
                                ("메모", meta.memo, MAX_NOTE)):
        if len(value.strip()) > limit:
            return f"{label}은 {limit}자까지 쓸 수 있어요."
        if any(ch in value for ch in _FORBIDDEN):
            return f"{label}에는 줄바꿈과 '#'을 쓸 수 없어요."
    if meta.mask_request != "yes" and meta.mask_note.strip():
        return "가려 달라는 요청이 '있음'일 때만 메모를 쓸 수 있어요."
    return None


def mask_value(meta: UploadMeta) -> str:
    """머리말 '가려달라는요청' 값. 있음 + 메모면 '있음 - 메모'."""
    note = meta.mask_note.strip()
    if meta.mask_request == "yes" and note:
        return f"{MASK_VALUES['yes']} - {note}"
    return MASK_VALUES[meta.mask_request]


def build_header(meta: UploadMeta, speakers: str = "") -> list[str]:
    """머리말 줄들 ('---' 포함). 빈 선택 칸(별명·메모·화자)은 줄을 만들지 않는다."""
    out = ["---"]
    if meta.title.strip():
        out.append(f"제목: {meta.title.strip()}")
    out.append(f"인터뷰날짜: {DATE_UNKNOWN if meta.date_unknown else (meta.date or '').strip()}")
    if meta.nickname.strip():
        out.append(f"별명: {meta.nickname.strip()}")
    if speakers.strip():
        out.append(f"화자: {speakers.strip()}")
    out.append(f"공개등급: {meta.visibility}")
    out.append(f"가려달라는요청: {mask_value(meta)}")
    if meta.memo.strip():
        out.append(f"메모: {meta.memo.strip()}")
    out.append("---")
    return out


def strip_header_block(lines: list[str]) -> tuple[list[str], dict[str, str]]:
    """txt 맨 위의 머리말 덩어리를 뗀다 → (나머지 줄, 읽은 값).

    split_header 가 알아본 머리말이면 그것을 뗀다. 칸 이름 오타로 하나도 알아보지 못했어도,
    '---' 두 줄 사이의 줄이 모두 '이름: 값' 모양이면 머리말로 보고 뗀다 (화면에서 이미 다시 입력했으므로).
    """
    header_lines, values, rest = split_header(lines)
    if header_lines:
        return rest, values
    first = next((i for i, line in enumerate(lines) if line.strip()), None)
    if first is None or lines[first].strip() != "---":
        return lines, {}
    end = next((i for i in range(first + 1, min(len(lines), first + 30)) if lines[i].strip() == "---"), None)
    if end is None:
        return lines, {}
    inside = [line for line in lines[first + 1 : end] if line.strip()]
    if inside and all((":" in line or "：" in line) for line in inside):
        return lines[end + 1 :], {}
    return lines, {}


def apply(raw: str, meta: UploadMeta) -> str:
    """입력 칸 값으로 만든 머리말을 원문 맨 위에 붙인 글 (txt 에 있던 머리말은 뗀다, 화자 줄은 옮긴다)."""
    lines = textlib.lines_of(raw)
    rest, old = strip_header_block(lines)
    while rest and not rest[0].strip():
        rest = rest[1:]
    return "\n".join([*build_header(meta, speakers=old.get("speakers", "")), "", *rest])
