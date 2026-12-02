"""꾸로록 설명 사실표 (app/rag/about_facts.py). 사실과 코드가 어긋나면 실패한다. AI 호출 없음."""

from pathlib import Path

import pytest

from app.rag.about_facts import (
    ASPECT_FACTS,
    FACT_BY_ID,
    FACTS,
    FALLBACK_FACTS,
    UNKNOWN_DEFAULT_FACTS,
)

ROOT = Path(__file__).resolve().parents[2]


def test_fact_ids_are_unique_and_sentences_are_short():
    assert len(FACT_BY_ID) == len(FACTS)
    for fact in FACTS:
        assert fact.id.startswith("F") and fact.text.strip()
        assert fact.text.endswith(("요.", "요")), fact.id  # 해요체
        assert len(fact.text) <= 80, fact.id


@pytest.mark.parametrize("fact", [f for f in FACTS if f.check], ids=lambda f: f.id)
def test_fact_still_matches_the_code(fact):
    """기능이 바뀌어 이 글자가 사라지면 사실표도 같이 고친다 (docs/proposals/about-generation-plan.md 5절)."""
    path, needle = fact.check
    text = (ROOT / path).read_text(encoding="utf-8")
    assert needle in text, f"{fact.id}: {path} 에 '{needle}' 가 없다"


def test_aspect_lists_point_to_known_facts():
    for table in (ASPECT_FACTS, FALLBACK_FACTS, UNKNOWN_DEFAULT_FACTS):
        for aspect, ids in table.items():
            assert ids, aspect
            assert all(i in FACT_BY_ID for i in ids), aspect
    for aspect, ids in FALLBACK_FACTS.items():
        assert set(ids) <= set(ASPECT_FACTS[aspect])  # 대체 답도 그 측면의 사실만 쓴다


def test_wrong_or_unverified_facts_are_left_out():
    """사실표 초안에서 틀림·확인 불가로 판정된 문장은 넣지 않는다."""
    assert not {"F25", "F30", "F34"} & set(FACT_BY_ID)
