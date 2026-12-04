"""
선배 카드에 그대로 보이는 두 말의 규칙 검사 (AI·DB 없이 항상 같은 결과).

  근황 (status_at_interview)  인터뷰 당시 무엇을 하고 있었는지. 15자 이내 명사형. 예: "대학 졸업 준비"
  택한 길 (path_label)        그 선배가 택한 길. 8~16자 명사구. 예: "검정고시로 대학에 간 길"

둘 다
  - 문장으로 끝나면 안 된다 ("~다", "~요")
  - 학교·회사·단체 이름, 실명·별명이 들어가면 안 된다 (학생에게 카드로 그대로 보이고, 익명 선배가 누구인지 드러날 수 있다)
    → 부르는 쪽이 '들어가면 안 되는 글자'(banned)를 모아서 넘긴다: 그 인물의 기관(organizations), 초안의 개인정보 의심 글자,
      별명·실명·원문의 말한 사람 표시. 거꾸로캠퍼스 자체는 막지 않는다.

같은 규칙을 화면(frontend/src/lib/importChecks.ts)도 미리 보여 준다. 최종 검사는 여기다.
쓰는 곳: 인터뷰 넣기 공개 전 검사(draft.publish_problems), 기존 데이터 채우기(scripts/fill_status_path_label.py).
"""

from __future__ import annotations

import re

STATUS_MAX_CHARS = 15  # 편지봉투 한 줄에 한글 15자가 들어간다 (화면에서 잰 값). 좁은 연락하기 창은 두 줄로 넘어간다
PATH_LABEL_MIN_CHARS = 8
PATH_LABEL_MAX_CHARS = 16
ALLOWED_NAMES = ("거꾸로캠퍼스", "거꾸로 캠퍼스", "거캠")  # 학교 자체는 누구인지 드러내지 않는다
MIN_BANNED_CHARS = 2  # 한 글자짜리는 다른 낱말 안에 우연히 들어 있기 쉬워서 검사하지 않는다

_SENTENCE_END = re.compile(r"(다|요)[.!?~…]*$")


def banned_words(*groups: list[str] | tuple[str, ...]) -> list[str]:
    """들어가면 안 되는 글자 목록을 정리한다 (빈 값·한 글자·가림 표시(○○)·거꾸로캠퍼스 제외, 긴 것부터)."""
    out: set[str] = set()
    for group in groups:
        for word in group or []:
            word = (word or "").strip()
            if len(word) < MIN_BANNED_CHARS or word in ALLOWED_NAMES or not word.strip("○"):
                continue
            out.add(word)
    return sorted(out, key=lambda w: (-len(w), w))


def _common(value: str, name: str, banned: list[str]) -> list[str]:
    out: list[str] = []
    if "\n" in value:
        out.append(f"{name}은 한 줄로 적어 주세요.")
    if _SENTENCE_END.search(value):
        out.append(f"{name}은 문장이 아니라 명사로 끝나게 적어 주세요 ('~다', '~요'로 끝나지 않게).")
    squashed = value.replace(" ", "")
    found = [w for w in banned if w in value or w.replace(" ", "") in squashed]
    if found:
        out.append(f"{name}에 이름·학교·회사 이름이 들어 있어요. 빼 주세요.")  # 어떤 글자인지는 메시지에 넣지 않는다 (로그에 남을 수 있다)
    return out


def status_problems(value: str, banned: list[str] | None = None) -> list[str]:
    """근황의 문제 (없으면 빈 목록). 비어 있는 것도 문제다."""
    value = (value or "").strip()
    if not value:
        return ["근황을 적어 주세요."]
    out = _common(value, "근황", banned or [])
    if len(value) > STATUS_MAX_CHARS:
        out.append(f"근황은 {STATUS_MAX_CHARS}자 이내로 적어 주세요 (지금 {len(value)}자).")
    return out


def path_label_problems(value: str, banned: list[str] | None = None) -> list[str]:
    """택한 길의 문제 (없으면 빈 목록). 비어 있는 것도 문제다."""
    value = (value or "").strip()
    if not value:
        return ["택한 길을 적어 주세요."]
    out = _common(value, "택한 길", banned or [])
    if not PATH_LABEL_MIN_CHARS <= len(value) <= PATH_LABEL_MAX_CHARS:
        out.append(f"택한 길은 {PATH_LABEL_MIN_CHARS}~{PATH_LABEL_MAX_CHARS}자로 적어 주세요 (지금 {len(value)}자).")
    return out
