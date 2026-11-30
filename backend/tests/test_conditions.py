"""
부정 표현("안 / 못 / 말고 / 대신 / 없이")과 동음이의어("자기개발") 처리 테스트. 실제 API 는 부르지 않는다.
2026-11-30 실제 테스트에서 틀린 세 질문이 다시 틀리지 않게 지킨다 (app/rag/conditions.py 머리말).
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.rag.conditions import UNIVERSITY, has_it_word, mask_non_it_dev, normalize_for_search, parse_conditions
from app.rag.config import RagSettings
from app.rag.generator import build_user_message
from app.rag.intent import IntentResult, apply_conditions, mentor_query
from app.rag.pipeline import RagPipeline
from app.rag.store import InMemoryVectorStore
from tests.test_rag_pipeline import FakeEmbedder, FakeGenerator, answer_output, make_chunk

client = TestClient(app)
ALL_UNI = set(UNIVERSITY)


# ---- 규칙: 포함·제외 나누기 ----


@pytest.mark.parametrize(
    "text, include, exclude",
    [
        ("돈이 없어서 대학 못 간 선배는?", set(), ALL_UNI),
        ("취업 안 하고 대학 간 선배", ALL_UNI, {"employment"}),
        ("대학 말고 다른 길을 간 선배 있어?", set(), ALL_UNI),
        ("창업 대신 취업을 택한 선배", {"employment"}, {"startup"}),
        ("유학 없이 디자인 공부한 선배", {"design_art"}, {"overseas_university"}),
        ("해외 대학 말고 국내 대학 간 선배", {"domestic_university"}, {"overseas_university"}),
        ("대학에 진학하지 않은 선배", set(), ALL_UNI),
        ("대학 가는 거 말고 다른 길", set(), ALL_UNI),
        ("대학이 아닌 길", set(), ALL_UNI),
        ("대학 안 가고 개발자로 일하는 선배", {"dev_it"}, ALL_UNI),
        # 부정 표현처럼 보이지만 아닌 것
        ("대학 안에서 뭐 했어?", ALL_UNI, set()),
        ("취업 안내 받고 싶어", {"employment"}, set()),
        ("대학생활이 재미있지 않았어?", ALL_UNI, set()),
        ("돈 없이 창업한 선배", {"startup"}, set()),  # '없이'는 '돈'에 붙었다
        ("창업 후 진학", {"startup"} | ALL_UNI, set()),
        # '실패'는 제외가 아니다: 그 길을 가려던 선배라 찾는 길로 둔다 ("못 간"은 그대로 제외)
        ("대학에 못 붙어서 재수한 선배", ALL_UNI, set()),
        ("대학 못 붙은 선배", ALL_UNI, set()),
        ("대학에 떨어져서 다시 준비한 선배", ALL_UNI, set()),
        ("대학에 떨어지고 나서 뭐 했어?", ALL_UNI, set()),
        ("대학 불합격 후에 어떻게 했어?", ALL_UNI, set()),
        ("수능 못 붙어서 재수했어", {"exam_prep"}, set()),
        ("대학 못 간 선배", set(), ALL_UNI),
    ],
)
def test_parse_conditions(text, include, exclude):
    cond = parse_conditions(text)
    assert cond.included == include
    assert cond.excluded == exclude


def test_excluded_phrase_is_removed_from_positive_text():
    cond = parse_conditions("돈이 없어서 대학 못 간 선배는?")
    assert cond.excluded_phrases == ["대학 못 간"]
    assert "대학" not in cond.positive_text  # 멘토 추천이 '대학'으로 점수를 주지 않게


# ---- 동음이의어 ----


@pytest.mark.parametrize(
    "text, is_it",
    [
        ("자기개발 어떻게 했어?", False),
        ("자기 개발 어떻게 했어?", False),
        ("개발도상국에서 봉사활동 한 선배", False),
        ("지역 개발 프로젝트를 했어", False),
        ("역량개발 프로그램", False),
        ("개발자로 취업한 선배", True),
        ("현재 개발 중인 앱", True),  # '재개발'이 아니다
        ("자기개발로 코딩을 배웠어", True),  # 코딩이 있으면 IT
    ],
)
def test_homonyms(text, is_it):
    assert has_it_word(text) is is_it


def test_mask_keeps_length_and_spelling_fix():
    assert len(mask_non_it_dev("자기개발 어떻게 했어?")) == len("자기개발 어떻게 했어?")
    assert normalize_for_search("자기 개발 어떻게 했어?") == "자기계발 어떻게 했어?"
    assert parse_conditions("자기개발 어떻게 했어?").included == set()


# ---- 멘토 추천 (demo 멘토: app/data/mentors_demo.json) ----


def recommended(question: str) -> tuple[list[str], bool]:
    data = client.post("/mentors/recommend", json={"question": question}).json()
    return [r["mentor"]["id"] for r in data["recommendations"]], data["is_fallback"]


def test_mentors_who_went_excluded_path_are_never_recommended():
    ids, fallback = recommended("돈이 없어서 대학 못 간 선배는?")
    assert not fallback
    assert set(ids) <= {"mt-06", "mt-07", "mt-08"}  # 대학에 간 멘토(mt-01·02·03·04·09)는 빠진다
    assert ids[0] in {"mt-06", "mt-08"}  # '대학 안 가기' 멘토가 먼저

    ids, _ = recommended("취업 안 하고 대학 간 선배")
    assert "mt-02" not in ids and "mt-06" not in ids  # 취업한 멘토
    assert ids and all(i in {"mt-01", "mt-03", "mt-04", "mt-09"} for i in ids)


def test_fallback_also_skips_excluded_mentors():
    ids, fallback = recommended("창업 대신 아무거나")
    assert "mt-01" not in ids and "mt-07" not in ids


def test_homonym_does_not_match_dev_mentors():
    ids, fallback = recommended("자기개발 어떻게 했어?")
    assert fallback  # '개발' 멘토로 맞추지 않는다
    ids, _ = recommended("개발도상국에서 봉사활동 한 선배 있어?")
    assert "mt-07" not in ids[:1]

    ids, fallback = recommended("대학 안 가고 개발자로 일하는 선배 있어?")
    assert not fallback and "mt-07" in ids  # 진짜 개발 질문은 그대로. 해외 대학에 간 mt-02 는 빠진다
    assert "mt-02" not in ids


def test_negated_keyword_does_not_score_for_positive_question():
    """'대학 안 가기' 멘토는 '국내 대학 간 선배'를 찾는 질문과 맞지 않는다."""
    ids, _ = recommended("해외 대학 말고 국내 대학 간 선배")
    assert "mt-06" not in ids and "mt-08" not in ids
    assert ids[0] == "mt-03"


# ---- 의도 분석 결과 보정 ----


def career(**kw):
    return IntentResult(intent="career_question", **kw)


def test_apply_conditions_moves_negated_tags_to_exclude():
    r = career(career_paths=["domestic_university"])  # 분석 모델이 '대학'만 보고 넣은 경우
    apply_conditions(r, "돈이 없어서 대학 못 간 선배는?")
    assert r.career_paths == [] and set(r.exclude_career_paths) == ALL_UNI


def test_apply_conditions_drops_homonym_dev_it():
    r = career(career_fields=["dev_it"])
    apply_conditions(r, "자기개발 어떻게 했어?")
    assert r.career_fields == []
    r = career(career_fields=["dev_it"])
    apply_conditions(r, "개발자로 일하는 선배")
    assert r.career_fields == ["dev_it"]


def test_negated_choice_is_not_compare_unless_judging():
    r = career(question_type="compare", career_paths=["employment", "domestic_university"])
    apply_conditions(r, "취업 안 하고 대학 간 선배")
    assert r.question_type == "experience" and r.career_paths == ["domestic_university"]
    r = career(question_type="compare")
    apply_conditions(r, "대학 말고 바로 취업하는 게 나을까?")
    assert r.question_type == "compare"  # 판단을 구하면 그대로


def test_apply_conditions_ignores_non_career_intents():
    r = IntentResult(intent="smalltalk")
    apply_conditions(r, "대학 안 가")
    assert r.exclude_career_paths == []


def test_mentor_query_carries_exclusions():
    r = career(exclude_career_paths=["startup"], exclude_career_fields=["dev_it"])
    query = mentor_query(r, "멘토 추천해줘")
    assert "창업 제외" in query and "개발 제외" in query
    assert parse_conditions(query).excluded == {"startup", "dev_it"}


# ---- 검색: 뺀 길의 선배는 뒤로 ----


def chunk(source_id, text, paths):
    return make_chunk(source_id, 1, text).model_copy(update={"career_paths": list(paths)})


WENT = chunk("went", "대학 이야기", ["domestic_university"])  # 질문 "대학" 과 유사도 1.0
SKIPPED = chunk("skipped", "대학 갭이어", ["gap_year"])  # 0.71


def pipeline(**settings):
    gen = FakeGenerator(answer_output(["skipped-01"]))
    s = RagSettings(similarity_floor=0.1, max_posts=2, **settings)
    return RagPipeline(FakeEmbedder(), InMemoryVectorStore([WENT, SKIPPED]), gen, s), gen


def test_excluded_path_people_are_pushed_back_not_removed():
    p, _ = pipeline(exclude_penalty=0.4)
    plain = p.retrieve("대학", career())
    assert [h.chunk.source_id for h in plain.hits] == ["went", "skipped"]
    found = p.retrieve("대학 못 간 선배", career(exclude_career_paths=list(UNIVERSITY)))
    assert [h.chunk.source_id for h in found.hits] == ["skipped", "went"]  # 뒤로 갔지만 남아 있다

    off, _ = pipeline(exclude_penalty=0.0)
    found = off.retrieve("대학 못 간 선배", career(exclude_career_paths=list(UNIVERSITY)))
    assert [h.chunk.source_id for h in found.hits] == ["went", "skipped"]


def test_rules_apply_even_without_intent_analysis():
    p, _ = pipeline(exclude_penalty=0.4)
    found = p.retrieve("대학 못 간 선배", None)
    assert found.hits[0].chunk.source_id == "skipped"


def test_excluded_people_get_no_reserved_seat():
    p, _ = pipeline(exclude_penalty=0.4)
    found = p.retrieve("대학", career(career_paths=["domestic_university"], exclude_career_paths=["domestic_university"]))
    assert "went" not in found.tagged_sources


def test_search_widens_when_something_is_excluded():
    """뺀 길의 조각이 뒤로 가도 남는 게 있게 더 넉넉히 찾는다."""
    calls = []

    class SpyStore(InMemoryVectorStore):
        def search(self, vector, top_k, **kw):
            calls.append(top_k)
            return super().search(vector, top_k, **kw)

    s = RagSettings(similarity_floor=0.1, top_k=2)
    p = RagPipeline(FakeEmbedder(), SpyStore([WENT, SKIPPED]), FakeGenerator(answer_output([])), s)
    p.retrieve("대학", career())
    found = p.retrieve("대학 못 간 선배", career(exclude_career_paths=list(UNIVERSITY)))
    assert calls == [2, 8]
    assert len(found.hits) <= 2  # 답변 모델에 넘기는 양은 그대로 (다시 줄 세운 뒤 top_k 개만)


def test_homonym_question_pushes_it_people_back():
    dev = make_chunk("dev", 1, "대학 이야기").model_copy(update={"career_fields": ["dev_it"]})
    other = make_chunk("other", 1, "대학 갭이어")
    s = RagSettings(similarity_floor=0.1, exclude_penalty=0.4)
    p = RagPipeline(FakeEmbedder(), InMemoryVectorStore([dev, other]), FakeGenerator(answer_output([])), s)
    assert p.retrieve("대학 개발자", career()).hits[0].chunk.source_id == "dev"
    assert p.retrieve("대학 자기개발", career()).hits[0].chunk.source_id == "other"


# ---- 답변 모델에 전달 ----


def test_generator_is_told_what_was_excluded():
    msg = build_user_message("대학 못 간 선배", [], career(exclude_career_paths=["domestic_university", "employment"]))
    assert "<excluded>국내 대학, 취업</excluded>" in msg
    assert "<excluded>" not in build_user_message("창업한 선배", [], career(career_paths=["startup"]))


# ---- 2단계: 멘토 추천 이유는 질문에 있는 말만 가리킨다 ----


def test_reason_only_quotes_words_in_the_question():
    from app.rag.conditions import join_mentor_query, split_mentor_query

    query = join_mentor_query("시간관리 팁 있을까?", ["디자인", "대학 진학"])
    assert split_mentor_query(query) == ("시간관리 팁 있을까?", "디자인 대학 진학")
    data = client.post("/mentors/recommend", json={"question": query}).json()
    assert data["recommendations"] and not data["is_fallback"]
    for r in data["recommendations"]:
        assert "질문 속" not in r["reason"]  # '디자인'은 학생이 쓴 말이 아니다
        assert r["reason"].startswith("찾는 길과 닮은 경험이 있어요")

    data = client.post("/mentors/recommend", json={"question": join_mentor_query("디자인 하는 선배", ["창업"])}).json()
    assert data["recommendations"][0]["reason"].startswith("질문 속 '디자인'")
    assert join_mentor_query("질문", []) == "질문"  # 덧붙일 말이 없으면 표시도 없다


def test_reason_tag_comes_from_question_words_first():
    """질문 속 말로 맞았으면, 태그(#…)도 그 말로 맞은 키워드를 쓴다 (덧붙인 '개발'이 붙지 않게)."""
    from app.rag.conditions import join_mentor_query

    data = client.post(
        "/mentors/recommend", json={"question": join_mentor_query("해외 대학 간 선배는 언제부터 준비했어?", ["개발", "취업"])}
    ).json()
    for r in data["recommendations"]:
        if r["reason"].startswith("질문 속"):
            assert "#개발" not in r["reason"] and "#취업" not in r["reason"], r["reason"]


# ---- 2단계 마무리: 정식 태그가 없는 분야("의대" → field_detail "의학") ----


def test_field_detail_terms():
    from app.rag.conditions import field_details_in

    assert field_details_in("의대 간 선배 있어?") == ["의학"]
    assert field_details_in("의과대학 다니는 선배") == ["의학"]
    assert field_details_in("의사가 되고 싶어") == ["의학"]
    assert field_details_in("의사결정을 잘하는 법") == []  # 의사결정의 의사는 아니다
    assert field_details_in("의사소통이 어려워") == []
    assert field_details_in("창업한 선배") == []


def test_field_detail_people_get_a_reserved_seat():
    """'의대' 질문: 유사도로는 걸리지 않는 의학 선배의 글을, 그 말이 나오는 조각으로 먼저 고른다."""

    class DetailStore(InMemoryVectorStore):
        def sources_with_field_detail(self, detail):
            return ["med"] if detail == "의학" else []

    med_intro = make_chunk("med", 1, "어떻게 지내요").model_copy(update={"career_fields": ["etc"]})
    med_body = make_chunk("med", 2, "체코에서 의과대학에 다녀요").model_copy(update={"chunk_index": 2, "chunk_id": "med-02"})
    other = make_chunk("other", 1, "대학 이야기")
    s = RagSettings(similarity_floor=0.5)
    p = RagPipeline(FakeEmbedder(), DetailStore([med_intro, med_body, other]), FakeGenerator(answer_output([])), s)
    found = p.retrieve("의대 대학 선배", career())
    assert found.tagged_sources == {"med"}
    assert [d.source_id for d in p.build_context(found)][0] == "med"
    assert "med-02" in {h.chunk.chunk_id for h in found.hits}  # '의과대학'이 나오는 조각
    # 의학 말이 없으면 그대로
    assert p.retrieve("대학 선배", career()).tagged_sources == set()
    # 상세 값을 못 찾는 저장소면 예전과 같다
    plain = RagPipeline(FakeEmbedder(), InMemoryVectorStore([other]), FakeGenerator(answer_output([])), s)
    assert plain.retrieve("의대 대학 선배", career()).tagged_sources == set()
