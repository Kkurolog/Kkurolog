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


def _files_under(folders: str):
    for folder in folders.split(","):
        for path in (ROOT / folder).rglob("*"):
            if path.is_file():
                yield path


@pytest.mark.parametrize("fact", [f for f in FACTS if f.absent], ids=lambda f: f.id)
def test_absent_feature_still_absent(fact):
    """'없는 기능' 사실(F70~): 그 기능이 생기면(파일 이름·내용에 걸리면) 사실표를 고친다."""
    import re

    folders, pattern = fact.absent
    rx = re.compile(pattern)
    hits = []
    for path in _files_under(folders):
        if rx.search(path.name):
            hits.append(str(path))
            continue
        if path.suffix in {".ts", ".tsx", ".js", ".jsx", ".json", ".css", ".html"}:
            if rx.search(path.read_text(encoding="utf-8", errors="ignore")):
                hits.append(str(path))
    assert not hits, f"{fact.id}: 없다고 적은 기능이 생겼다 → 사실표를 고친다: {hits[:3]}"


@pytest.mark.parametrize("fact", [f for f in FACTS if f.must], ids=lambda f: f.id)
def test_required_words_are_in_the_fact_itself(fact):
    """검사 8 의 필수 낱말은 사실 문장 안에 있어야 한다 (사실을 그대로 쓴 문장이 걸리면 안 된다)."""
    for group in fact.must:
        assert any(word in fact.text for word in group), (fact.id, group)


def test_absent_facts_are_offered_for_what():
    from app.rag.about_facts import ABSENT

    absent = [f.id for f in FACTS if f.category == ABSENT]
    assert absent and set(absent) <= set(ASPECT_FACTS["what"])
