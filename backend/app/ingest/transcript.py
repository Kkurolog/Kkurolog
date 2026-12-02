"""
받아쓰기 대본(클로바노트 등)을 올릴 때 한 가지 모양으로 바꾼다. (AI 없이 항상 같은 결과)

올라오는 txt 는 생김새가 여러 가지다. 여기서 한 가지 모양으로 바꿔 두면, 그 뒤(AI 분석·검토·공개)는 모두 같은 길을 간다.

| 형식 (format)        | 원문 생김새                              | 바꾼 뒤                          |
| speaker_time        | "이름 / 00:14" 줄 다음에 말               | "이름: 말" (말한 사람이 바뀔 때마다 빈 줄) |
| participant_time    | "참석자 1 00:06" 줄 다음에 말              | "참석자 1: 말"                    |
| time_only           | "00:14" 줄 다음에 말 (말한 사람 표시 없음)   | 말만 (차례가 바뀔 때마다 빈 줄)        |
| plain               | 그 밖 (기사형 인터뷰, 에세이, 문단만 있는 대본) | 그대로                           |

같이 하는 일
- 머리말: 파일 맨 위 "---" 두 줄 사이에 "인터뷰날짜: 2026-11-20" 처럼 적은 정보를 읽는다 (없어도 된다).
- 맞장구 빼기: "네", "음", "아하" 처럼 맞장구만 있는 말이 다른 사람의 말 중간에 끼어들었으면 뺀다 → 졸업생의 답이 중간에 끊기지 않는다.
  질문 바로 뒤의 "네."(대답)와 말한 사람 표시가 없는 대본의 맞장구는 남긴다.
- 형식 알아보기: 차례 시작 줄이 3개 이상이고 글 줄의 20% 이상일 때만 대본으로 본다 (기사 속 시간표 몇 줄은 대본이 아니다).
- 받아쓰기 교정: app/ingest/stt_glossary.json 에 적어 둔 틀린 말을 바른 말로 바꾼다 (예: 버캠 → 거캠).
  무엇을 몇 번째 줄에서 바꿨는지 기록해 검토 화면에 보여준다.
- 꼬리 빼기: 맨 끝의 "clovanote.naver.com" 같은 내보내기 꼬리 줄.

시간 표시("00:14")는 버린다. 줄 번호는 바꾼 뒤의 글 기준이다 (검토 화면도 같은 글을 보여준다).
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.ingest import text as textlib

Format = Literal["speaker_time", "participant_time", "time_only", "plain"]

FORMAT_NAMES: dict[str, str] = {
    "speaker_time": "받아쓰기 대본 (말한 사람 + 시간)",
    "participant_time": "받아쓰기 대본 (참석자 번호 + 시간)",
    "time_only": "받아쓰기 대본 (시간만, 말한 사람 표시 없음)",
    "plain": "일반 글 (기사형 인터뷰·에세이·문단만 있는 대본)",
}

GLOSSARY_PATH = Path(__file__).resolve().parent / "stt_glossary.json"  # app/data/ 는 .gitignore 의 data/ 에 걸려서 여기에 둔다
MIN_TURN_HEADERS = 3  # 이런 줄이 이만큼 있어야 받아쓰기 대본으로 본다 (우연히 한두 줄 닮은 글을 잘못 바꾸지 않게)
MIN_TURN_HEADER_RATIO = 0.2  # 그리고 글이 있는 줄의 이 비율 이상이어야 한다
MAX_BACKCHANNEL_CHARS = 15
MAX_CORRECTIONS = 300  # 기록으로 남기는 교정 개수 (이보다 많아도 교정은 모두 한다)

_TIME = r"\d{1,2}:\d{2}(?::\d{2})?"
_SPEAKER_TIME = re.compile(rf"^(?P<speaker>[^/]{{1,30}}?)\s*/\s*(?P<time>{_TIME})$")
_PARTICIPANT_TIME = re.compile(rf"^(?P<speaker>(?:참석자|화자|Speaker)\s*\d+)\s+(?P<time>{_TIME})$", re.IGNORECASE)
_TIME_ONLY = re.compile(rf"^(?P<time>{_TIME})$")
_FOOTER = re.compile(r"^(?:https?://)?clovanote\.naver\.com\S*$", re.IGNORECASE)
_PUNCT = re.compile(r"[.,!?~…·\"'“”‘’()\[\]]+")

# 이 말들로만 이루어진 짧은 말은 맞장구로 본다. ("네 맞습니다" 같은 대답은 내용이 있어서 남긴다)
BACKCHANNEL_WORDS = frozenset({
    "네", "네네", "네네네", "넵", "예", "예예", "음", "음음", "아", "어", "응", "응응", "오", "와", "아하", "아아",
    "그쵸", "그렇죠", "그죠", "하하", "ㅎㅎ", "ㅋㅋ",
})

# 머리말에 쓸 수 있는 이름 → 코드에서 쓰는 이름
HEADER_KEYS: dict[str, str] = {
    "인터뷰날짜": "date", "날짜": "date",
    "별명": "nickname",
    "화자": "speakers",
    "공개등급": "visibility",
    "가려달라는요청": "mask_request",
    "메모": "memo",
}


class Correction(BaseModel):
    line: int  # 바꾼 뒤 글의 줄 번호 (1부터)
    before: str = Field(..., max_length=50)
    after: str = Field(..., max_length=50)


class PrepReport(BaseModel):
    """올릴 때 자동으로 한 정리 기록. 검토 화면에 그대로 보여준다 (무엇을 건드렸는지 사람이 알 수 있게)."""

    format: Format = "plain"
    turns: int = 0  # 말 차례 수 (맞장구를 뺀 뒤)
    dropped_backchannels: int = 0
    removed_footer_lines: int = 0
    header: dict[str, str] = Field(default_factory=dict)  # 머리말에서 읽은 값 (date, nickname, speakers, visibility …)
    corrections: list[Correction] = Field(default_factory=list)
    corrections_total: int = 0


class Standardized(BaseModel):
    text: str
    report: PrepReport


# ---------------------------------------------------------------- 머리말
def split_header(lines: list[str]) -> tuple[list[str], dict[str, str], list[str]]:
    """맨 위 '---' 두 줄 사이를 머리말로 읽는다 → (머리말 줄, 읽은 값, 나머지 줄). 머리말이 없으면 ([], {}, lines)."""
    first = next((i for i, line in enumerate(lines) if line.strip()), None)
    if first is None or lines[first].strip() != "---":
        return [], {}, lines
    end = next((i for i in range(first + 1, min(len(lines), first + 30)) if lines[i].strip() == "---"), None)
    if end is None:
        return [], {}, lines
    values: dict[str, str] = {}
    for line in lines[first + 1 : end]:
        key, sep, value = line.partition(":")
        if not sep:
            key, sep, value = line.partition("：")
        value = value.split("#", 1)[0].strip()  # '#' 뒤는 설명
        name = HEADER_KEYS.get(key.replace(" ", ""))
        if name and value:
            values[name] = value[:200]
    if not values:
        return [], {}, lines  # '---' 로 시작하지만 머리말이 아닌 글
    return lines[first : end + 1], values, lines[end + 1 :]


# ---------------------------------------------------------------- 형식 알아보기
def detect_format(lines: list[str]) -> Format:
    counts = {"speaker_time": 0, "participant_time": 0, "time_only": 0}
    for line in lines:
        line = line.strip()
        if _PARTICIPANT_TIME.match(line):
            counts["participant_time"] += 1
        elif _SPEAKER_TIME.match(line):
            counts["speaker_time"] += 1
        elif _TIME_ONLY.match(line):
            counts["time_only"] += 1
    best = max(counts, key=lambda k: counts[k])
    filled = sum(1 for line in lines if line.strip())
    # 대본은 차례 시작 줄이 글 줄의 절반쯤 된다. 기사에 시간표 몇 줄이 섞인 정도로는 대본으로 보지 않는다
    if counts[best] < MIN_TURN_HEADERS or counts[best] < filled * MIN_TURN_HEADER_RATIO:
        return "plain"
    return best  # type: ignore[return-value]


def _turn_header(line: str, fmt: Format) -> tuple[bool, str]:
    """이 줄이 말 차례의 시작 줄인가 → (맞다/아니다, 말한 사람)."""
    line = line.strip()
    if fmt == "speaker_time":
        m = _SPEAKER_TIME.match(line)
        return (True, re.sub(r"\s+", " ", m.group("speaker")).strip()) if m else (False, "")
    if fmt == "participant_time":
        m = _PARTICIPANT_TIME.match(line)
        return (True, re.sub(r"\s+", " ", m.group("speaker")).strip()) if m else (False, "")
    return (bool(_TIME_ONLY.match(line)), "")


def is_backchannel(turn_lines: list[str]) -> bool:
    text = _PUNCT.sub(" ", " ".join(turn_lines)).strip()
    if not text or len(text) > MAX_BACKCHANNEL_CHARS:
        return not text
    return all(word in BACKCHANNEL_WORDS for word in text.split())


def _interrupts(before: list[tuple[str, list[str]]], after: list[tuple[str, list[str]]], speaker: str) -> bool:
    """이 맞장구가 다른 사람의 말 중간에 끼어든 것인가 (그때만 뺀다).
    "엑시트하고 바로 취업했어요?" 다음의 "네."는 대답이라 남긴다. 말한 사람 표시가 없는 대본은 알 수 없어서 남긴다."""
    if not speaker or not before:
        return False
    prev_speaker, prev_said = before[-1]
    nxt = next(((s, w) for s, w in after if w and not is_backchannel(w)), None)
    if nxt is None or prev_speaker == speaker or nxt[0] != prev_speaker:
        return False
    return not prev_said[-1].rstrip().endswith(("?", "？"))


# ---------------------------------------------------------------- 받아쓰기 교정
@lru_cache(maxsize=1)
def load_glossary() -> dict[str, list[str]]:
    """{바른 말: [틀리게 받아쓴 말, …]}. 파일이 없거나 깨졌으면 교정하지 않는다."""
    try:
        data = json.loads(GLOSSARY_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {right: [w for w in wrongs if isinstance(w, str) and w and w != right]
            for right, wrongs in data.items() if isinstance(right, str) and isinstance(wrongs, list) and not right.startswith("_")}


def apply_glossary(lines: list[str], glossary: dict[str, list[str]], first_line: int = 1) -> tuple[list[str], list[Correction], int]:
    """lines 의 틀린 말을 바꾼다 → (바꾼 줄, 기록, 바꾼 곳 수). first_line: lines[0] 의 줄 번호."""
    pairs = sorted(((wrong, right) for right, wrongs in glossary.items() for wrong in wrongs), key=lambda p: -len(p[0]))
    out: list[str] = []
    record: list[Correction] = []
    total = 0
    for offset, line in enumerate(lines):
        for wrong, right in pairs:
            n = line.count(wrong)
            if not n:
                continue
            line = line.replace(wrong, right)
            total += n
            if len(record) < MAX_CORRECTIONS:
                record.append(Correction(line=first_line + offset, before=wrong[:50], after=right[:50]))
        out.append(line)
    return out, record, total


# ---------------------------------------------------------------- 한 가지 모양으로
def standardize(raw: str, glossary: dict[str, list[str]] | None = None) -> Standardized:
    """올린 txt → 한 가지 모양의 글 + 무엇을 했는지 기록. 글의 내용(말)은 교정 사전에 있는 말 말고는 바꾸지 않는다."""
    lines = textlib.lines_of(raw)
    header_lines, header, body = split_header(lines)
    report = PrepReport(header=header)

    while body and (not body[-1].strip() or _FOOTER.match(body[-1].strip())):
        if body[-1].strip():
            report.removed_footer_lines += 1
        body.pop()

    fmt = detect_format(body)
    report.format = fmt
    if fmt == "plain":
        out = body
    else:
        preamble: list[str] = []  # 첫 차례 앞에 있는 줄 (제목 등)
        turns: list[tuple[str, list[str]]] = []
        for line in body:
            is_header, speaker = _turn_header(line, fmt)
            if is_header:
                turns.append((speaker, []))
            elif not line.strip():
                continue
            elif turns:
                turns[-1][1].append(line.strip())
            else:
                preamble.append(line)

        kept: list[tuple[str, list[str]]] = []
        for i, (speaker, said) in enumerate(turns):
            if not said:
                continue  # 시간 줄만 있고 말이 없는 차례
            if is_backchannel(said) and _interrupts(kept, turns[i + 1 :], speaker):
                report.dropped_backchannels += 1
                continue
            if kept and speaker and kept[-1][0] == speaker:
                kept[-1][1].extend(said)  # 맞장구를 빼고 나니 같은 사람이 이어서 말함 → 한 차례로
            else:
                kept.append((speaker, list(said)))
        report.turns = len(kept)

        out = list(preamble)
        for speaker, said in kept:
            if out:
                out.append("")
            out.append(f"{speaker}: {said[0]}" if speaker else said[0])
            out.extend(said[1:])

    while out and not out[0].strip():
        out = out[1:]
    prefix = [*header_lines, ""] if header_lines else []
    out, report.corrections, report.corrections_total = apply_glossary(
        out, load_glossary() if glossary is None else glossary, first_line=len(prefix) + 1)
    return Standardized(text="\n".join([*prefix, *out]), report=report)


def describe(report: PrepReport) -> str:
    """기록을 한 줄 글로 (로그·테스트용. 원문 글자는 넣지 않는다)."""
    parts = [FORMAT_NAMES[report.format]]
    if report.dropped_backchannels:
        parts.append(f"맞장구 {report.dropped_backchannels}개 뺌")
    if report.corrections_total:
        parts.append(f"받아쓰기 교정 {report.corrections_total}곳")
    if report.header:
        parts.append("머리말 있음")
    return " · ".join(parts)
