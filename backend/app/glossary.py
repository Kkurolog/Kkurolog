"""
거꾸로캠퍼스 용어 사전 (app/glossary_terms.json). 두 군데에서 쓴다.

1. 받아쓰기 교정 (app/ingest/transcript.py): 용어의 stt(틀리게 받아쓴 말)를 바른 말로 바꾼다.
2. 답변 (app/rag/generator.py): 학생 질문이나 근거 글에 나온 용어의 설명을 AI 에게 함께 준다.
   → **confirmed 가 true 이고 definition 이 있는 용어만** 준다. 확인 안 된 초안이 답변에 섞이지 않게.

사전은 사람이 고치는 파일이다. 파일이 없거나 깨졌으면 빈 사전으로 동작한다 (답변·업로드를 막지 않는다).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

TERMS_PATH = Path(__file__).resolve().parent / "glossary_terms.json"
MAX_TERMS_PER_ANSWER = 8
MAX_DEFINITION_CHARS = 200


@dataclass(frozen=True)
class Term:
    term: str
    definition: str = ""
    aliases: tuple[str, ...] = field(default_factory=tuple)
    stt: tuple[str, ...] = field(default_factory=tuple)
    confirmed: bool = False

    @property
    def usable(self) -> bool:
        """답변에 써도 되는가."""
        return self.confirmed and bool(self.definition)


def _strings(value) -> tuple[str, ...]:
    return tuple(v.strip() for v in value if isinstance(v, str) and v.strip()) if isinstance(value, list) else ()


def parse_terms(data) -> list[Term]:
    terms: list[Term] = []
    for item in (data or {}).get("terms", []) if isinstance(data, dict) else []:
        if not isinstance(item, dict) or not isinstance(item.get("term"), str) or not item["term"].strip():
            continue
        name = item["term"].strip()
        definition = item.get("definition") if isinstance(item.get("definition"), str) else ""
        terms.append(Term(
            term=name,
            definition=definition.strip()[:MAX_DEFINITION_CHARS],
            aliases=tuple(a for a in _strings(item.get("aliases")) if a != name),
            stt=tuple(w for w in _strings(item.get("stt")) if w != name),
            confirmed=item.get("confirmed") is True,
        ))
    return terms


@lru_cache(maxsize=1)
def load_terms() -> tuple[Term, ...]:
    try:
        return tuple(parse_terms(json.loads(TERMS_PATH.read_text(encoding="utf-8"))))
    except (OSError, ValueError):
        return ()


def stt_corrections(terms: tuple[Term, ...] | list[Term] | None = None) -> dict[str, list[str]]:
    """받아쓰기 교정용: {바른 말: [틀리게 받아쓴 말, …]}. 설명 확인 여부와 상관없이 쓴다 (말만 바꾸는 것이라)."""
    return {t.term: list(t.stt) for t in (load_terms() if terms is None else terms) if t.stt}


def terms_in(texts: list[str], terms: tuple[Term, ...] | list[Term] | None = None, limit: int = MAX_TERMS_PER_ANSWER) -> list[Term]:
    """texts(질문·근거 글)에 나온 용어 가운데 답변에 써도 되는 것. 사전 순서대로 limit 개까지."""
    haystack = "\n".join(texts).lower()
    found = []
    for t in (load_terms() if terms is None else terms):
        if t.usable and any(name.lower() in haystack for name in (t.term, *t.aliases)):
            found.append(t)
    return found[:limit]
