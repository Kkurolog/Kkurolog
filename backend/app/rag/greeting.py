"""
인사말 판별 (규칙만, AI 호출 없음). 계획: docs/proposals/greeting-plan.md ①②단계.

흐름
  ① 정규화: 판정용 글을 따로 만든다 (원문은 바꾸지 않는다. 위기 정규식·의도 분석·검색·질문 기록에는 원문이 간다)
     - 앞뒤 공백, 문장부호·이모지를 지운다. 끝 물음표 하나는 남긴다 ("안녕?", "잘 지내?")
     - 같은 글자가 3번 넘게 이어지면 2번으로 ("안녕하세요오오오" → "안녕하세요오오")
     - 글 전체가 같은 덩어리의 반복이면 하나로 ("ㅎㅇㅎㅇ" → "ㅎㅇ", "방가방가" → "방가")
     - 영타 복원: 글자가 모두 영문 자판 문자면 두벌식으로 바꿔 본다 ("dkssud" → "안녕").
       바꾼 글이 kind 정규식에 전체 일치할 때만 쓴다. hi·ok·thx·lol 같은 영어 원문(english_keep)은 바꾸지 않는다
  ② 뿌리 규칙: kind(hello·howareyou·bye·thanks·laugh) 정규식에 판정용 글 '전체'가 맞고,
     max_chars 자 이하, 막는 낱말(진로·꾸로록·요청 낱말, 진로 태그 낱말, IT 낱말)·감정 낱말·ㅠㅜ 가 없을 때만 확정한다.
     앞 대화(previous_question)와 상관없이 적용한다 ("고마워"는 무엇 뒤에 와도 감사다).
  확정하지 못하면 None → 지금처럼 Haiku 의도 분석.

규칙·문구는 intent_rules.json 에 둔다 (data/ 폴더가 아니다: 코드와 함께 바뀌는 설정이다).
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from app.rag.conditions import IT_WORDS, TERMS

RULES_PATH = Path(__file__).with_name("intent_rules.json")
RULES = json.loads(RULES_PATH.read_text(encoding="utf-8"))

MAX_CHARS: int = RULES["max_chars"]
BLOCK_CHARS: list[str] = RULES["block_chars"]
ENGLISH_KEEP: set[str] = set(RULES["english_keep"])
KIND_PATTERNS: dict[str, re.Pattern] = {kind: re.compile(p) for kind, p in RULES["kinds"].items()}
REPLIES: dict[str, str] = {k: v for k, v in RULES["replies"].items() if not k.startswith("_")}
# 막는 낱말: 설정 파일의 낱말 + 진로 태그 낱말(conditions.TERMS) + IT 낱말. 소문자로 비교한다
BLOCK_WORDS: list[str] = list(
    dict.fromkeys([*RULES["block_words"], *(t.replace(" ", "") for t, _, _ in TERMS), *IT_WORDS])
)
BLOCK_WORDS_LOWER = [w.lower() for w in BLOCK_WORDS]


@dataclass(frozen=True)
class GreetingMatch:
    kind: str
    restored: bool  # 영타 복원으로 잡았는지

    @property
    def stage(self) -> str:
        """질문 기록의 intent_model 칸에 적는 판정 주체. 예: "rule:bye", "rule:hello(영타)"."""
        return f"rule:{self.kind}" + ("(영타)" if self.restored else "")


# ---------------------------------------------------------------------------
# ① 정규화
# ---------------------------------------------------------------------------
_KEEP_CHARS = re.compile(r"[^가-힣ㄱ-ㅣa-zA-Z0-9\s?]")  # 한글·자모·영문·숫자·공백·물음표 말고는 지운다 (문장부호·이모지)
_RUN = re.compile(r"(.)\1{2,}")  # 같은 글자 3번 넘게
_CHUNK_REPEAT = re.compile(r"(.{2,}?)\1+")  # 2글자 넘는 덩어리의 반복 (한 글자 반복은 _RUN 이 맡는다: "하하하" → "하하")


def normalize(text: str) -> str:
    """판정용 글. 원문은 그대로 두고 이 글로만 판정한다."""
    s = _KEEP_CHARS.sub(" ", text or "")  # 문장부호는 띄어쓰기로 ("꾸로록아,안녕" → "꾸로록아 안녕")
    s = re.sub(r"\s+", " ", s).strip().lower()
    question = s.endswith("?")
    s = s.rstrip("? ") if question else s  # 끝 물음표는 떼었다가 마지막에 하나만 붙인다. 가운데 물음표는 남겨 둔다 (전체 일치에서 걸린다)
    s = _RUN.sub(r"\1\1", s)
    whole = _CHUNK_REPEAT.fullmatch(s)
    if whole:
        s = whole.group(1)
    return s + ("?" if question else "")


# ---------------------------------------------------------------------------
# 영타 → 두벌식 한글
# ---------------------------------------------------------------------------
_KEY = {
    "q": "ㅂ", "w": "ㅈ", "e": "ㄷ", "r": "ㄱ", "t": "ㅅ", "y": "ㅛ", "u": "ㅕ", "i": "ㅑ", "o": "ㅐ", "p": "ㅔ",
    "a": "ㅁ", "s": "ㄴ", "d": "ㅇ", "f": "ㄹ", "g": "ㅎ", "h": "ㅗ", "j": "ㅓ", "k": "ㅏ", "l": "ㅣ",
    "z": "ㅋ", "x": "ㅌ", "c": "ㅊ", "v": "ㅍ", "b": "ㅠ", "n": "ㅜ", "m": "ㅡ",
    "Q": "ㅃ", "W": "ㅉ", "E": "ㄸ", "R": "ㄲ", "T": "ㅆ", "O": "ㅒ", "P": "ㅖ",
}
_CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_JUNG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
_JONG = ["", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ", "ㄿ", "ㅀ", "ㅁ", "ㅂ", "ㅄ",
         "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"]
_VOWEL_PAIR = {("ㅗ", "ㅏ"): "ㅘ", ("ㅗ", "ㅐ"): "ㅙ", ("ㅗ", "ㅣ"): "ㅚ", ("ㅜ", "ㅓ"): "ㅝ", ("ㅜ", "ㅔ"): "ㅞ",
               ("ㅜ", "ㅣ"): "ㅟ", ("ㅡ", "ㅣ"): "ㅢ"}
_JONG_PAIR = {("ㄱ", "ㅅ"): "ㄳ", ("ㄴ", "ㅈ"): "ㄵ", ("ㄴ", "ㅎ"): "ㄶ", ("ㄹ", "ㄱ"): "ㄺ", ("ㄹ", "ㅁ"): "ㄻ",
              ("ㄹ", "ㅂ"): "ㄼ", ("ㄹ", "ㅅ"): "ㄽ", ("ㄹ", "ㅌ"): "ㄾ", ("ㄹ", "ㅍ"): "ㄿ", ("ㄹ", "ㅎ"): "ㅀ",
              ("ㅂ", "ㅅ"): "ㅄ"}
_JONG_SPLIT = {v: k for k, v in _JONG_PAIR.items()}
_ENGLISH_ONLY = re.compile(r"[a-zA-Z ]+")


def _compose(jamos: list[str]) -> str:
    out: list[str] = []
    cho = jung = jong = None

    def flush() -> None:
        nonlocal cho, jung, jong
        if cho and jung:
            out.append(chr(0xAC00 + (_CHO.index(cho) * 21 + _JUNG.index(jung)) * 28 + _JONG.index(jong or "")))
        else:
            out.extend(x for x in (cho, jung) if x)
        cho = jung = jong = None

    for j in jamos:
        if j == " ":
            flush()
            out.append(" ")
        elif j in _CHO:  # 자음
            if cho and jung and not jong and j in _JONG:
                jong = j
            elif jong and (jong, j) in _JONG_PAIR:
                jong = _JONG_PAIR[(jong, j)]
            else:
                flush()
                cho = j
        else:  # 모음
            if cho and not jung:
                jung = j
            elif jung and not jong and (jung, j) in _VOWEL_PAIR:
                jung = _VOWEL_PAIR[(jung, j)]
            elif jong:  # 받침이 다음 글자의 첫소리로 넘어간다 ("dkssud": 안 + 녕)
                first, moved = _JONG_SPLIT.get(jong, (None, jong))
                jong = first
                flush()
                cho, jung = moved, j
            else:
                flush()
                out.append(j)
    flush()
    return "".join(out)


def restore_english_typing(text: str) -> str | None:
    """한글 자판으로 친 영문("dkssud")을 한글("안녕")로. 영문 자판 글자만으로 된 글이 아니면 None."""
    if not _ENGLISH_ONLY.fullmatch(text or ""):
        return None
    return _compose([_KEY.get(c, _KEY.get(c.lower(), c)) for c in text])


# ---------------------------------------------------------------------------
# ② 뿌리 규칙
# ---------------------------------------------------------------------------
def _blocked(judge: str) -> bool:
    from app.rag.intent import has_emotion_word  # intent.py 가 이 파일을 부르므로 함수 안에서 부른다

    bare = judge.replace(" ", "").rstrip("?")
    if len(bare) > MAX_CHARS:
        return True
    if any(c in judge for c in BLOCK_CHARS):
        return True
    if any(w in bare for w in BLOCK_WORDS_LOWER):
        return True
    return has_emotion_word(judge)


# 이름을 부르는 인사: "꾸로록·꾸로록아·꾸로록야"가 글의 맨 앞이나 맨 뒤에 따로 붙어 있을 때만 떼어 낸다.
#   "안녕 꾸로록", "꾸로록아 안녕", "꾸로록 고마워" → 떼고 판정 / "꾸로록이 뭐야"(조사가 붙음), "꾸로록아"(이름만),
#   "안녕 꾸로록 너 뭐야"(뒤에 다른 말) → 떼지 않는다 → '꾸로록'이 막는 낱말이라 Haiku 로 간다
_NAME = r"꾸로록(?:아|야)?"
_NAME_BEFORE = re.compile(rf"{_NAME} (?P<rest>.+)")
_NAME_AFTER = re.compile(rf"(?P<rest>.+?) {_NAME}(?P<q>\??)")


def _strip_name(judge: str) -> str:
    before = _NAME_BEFORE.fullmatch(judge)
    if before:
        return normalize(before["rest"])
    after = _NAME_AFTER.fullmatch(judge)
    if after:
        return normalize(after["rest"] + after["q"])
    return judge


def _kind_of(judge: str) -> str | None:
    judge = _strip_name(judge)
    if _blocked(judge):
        return None
    for kind, pattern in KIND_PATTERNS.items():
        if pattern.fullmatch(judge):
            return kind
    return None


def match_greeting(question: str) -> GreetingMatch | None:
    """규칙으로 인사를 확정할 수 있으면 kind, 아니면 None (→ Haiku 의도 분석)."""
    judge = normalize(question)
    kind = _kind_of(judge)
    if kind:
        return GreetingMatch(kind, restored=False)
    raw = re.sub(r"\s+", " ", (question or "").strip().rstrip("!?.~,")).strip()
    if raw.lower() in ENGLISH_KEEP:  # hi·ok·thx·lol 같은 영어는 영타로 바꾸지 않는다
        return None
    restored = restore_english_typing(raw)
    if restored is None:
        return None
    kind = _kind_of(normalize(restored))  # 바꾼 글이 kind 에 전체 일치할 때만 쓴다
    return GreetingMatch(kind, restored=True) if kind else None
