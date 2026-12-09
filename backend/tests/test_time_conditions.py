"""시간·정리 조건 ("2023년 인터뷰", "최근 선배들", "정리해줘") 테스트. 실제 API 는 부르지 않는다 (가짜 객체 사용)."""

import json
from datetime import date
from types import SimpleNamespace

from app.rag.config import RagSettings
from app.rag.generator import build_user_message, format_selection
from app.rag.intent import ClaudeIntentAnalyzer, IntentResult, clean_time_conditions
from app.rag.messages import NO_TIME_MATCH_MESSAGE
from app.rag.pipeline import RagPipeline, in_years, pick_posts, retrieval_record
from app.rag.store import InMemoryVectorStore
from tests.test_intent import FakeAnalyzer
from tests.test_rag_pipeline import FakeEmbedder, FakeGenerator, answer_output, make_chunk


def dated(source_id, text, published_at, paths=("startup",)):
    # 글마다 다른 사람이다 (make_chunk 는 모든 조각을 같은 person_id 로 만든다 → 그대로 두면 pick_posts 가 한 사람의 글로 본다)
    return make_chunk(source_id, 1, text).model_copy(
        update={"person_id": f"p-{source_id}", "published_at": published_at, "career_paths": list(paths)}
    )


# 질문 "창업" 과의 유사도: 창업 이야기 1.0 / 창업 대학 0.71 / 갭이어 0
POSTS = [
    dated("y2022", "창업 이야기", "2022-04-11"),
    dated("y2023a", "창업 대학", "2023-03-02"),
    dated("y2023b", "갭이어", "2023-10-20", paths=("gap_year",)),
    dated("y2024", "창업 대학", "2024-06-01"),
    dated("y2026", "창업 대학", "2026-11-24"),
    dated("nodate", "창업 이야기", None),
]


def career(**kw):
    return IntentResult(intent="career_question", **kw)


def pipeline(posts=POSTS, analyzer=None, **settings):
    gen = FakeGenerator(answer_output([posts[0].chunk_id]))
    s = RagSettings(similarity_floor=0.1, max_posts=3, **settings)
    return RagPipeline(FakeEmbedder(), InMemoryVectorStore(list(posts)), gen, s, intent_analyzer=analyzer), gen


def sources(found):
    return {h.chunk.source_id for h in found.hits}


# ---- 조건이 없으면 지금과 같다 ----


def test_no_condition_keeps_default_search():
    p, _ = pipeline()
    found = p.retrieve("창업", career())
    assert found.by_date is False and found.max_posts is None
    assert "y2023b" not in sources(found)  # 유사도 0 인 글은 하한에 걸려 빠진다 (평소 검색)


def test_no_condition_adds_nothing_to_generator_message():
    plain = build_user_message("창업", [], career())
    assert "<selection>" not in plain and "<overview/>" not in plain
    assert format_selection(None) == "" and format_selection(career()) == ""


# ---- 연도 범위 ----


def test_year_range_keeps_only_posts_from_those_years():
    p, _ = pipeline()
    found = p.retrieve("창업", career(year_from=2023, year_to=2023))
    assert sources(found) == {"y2023a", "y2023b"}  # 연도가 관련성의 근거라 유사도 0 인 글도 남는다
    assert "nodate" not in sources(found)  # 날짜를 모르는 글은 연도 범위가 있으면 뺀다


def test_open_ended_year_range():
    p, _ = pipeline()
    assert sources(p.retrieve("창업", career(year_from=2024))) == {"y2024", "y2026"}
    assert sources(p.retrieve("창업", career(year_to=2022))) == {"y2022"}


def test_year_range_searches_wide():
    """글이 적어 Top-K 안에 그 연도의 글이 없을 수 있으니 time_scan_k 만큼 꺼낸다."""
    calls = []

    class SpyStore(InMemoryVectorStore):
        def search(self, vector, top_k, **kw):
            calls.append(top_k)
            return super().search(vector, top_k, **kw)

    s = RagSettings(similarity_floor=0.1, top_k=2, time_scan_k=50)
    p = RagPipeline(FakeEmbedder(), SpyStore(list(POSTS)), FakeGenerator(answer_output([])), s)
    p.retrieve("창업", career(year_from=2023, year_to=2023))
    assert calls == [50]


def test_year_range_applies_to_tag_search_too():
    p, _ = pipeline()
    found = p.retrieve("창업", career(career_paths=["startup"], year_from=2024))
    assert found.tagged_sources == {"y2024", "y2026"}


def test_no_post_in_years_answers_without_calling_generator():
    analyzer = FakeAnalyzer(career(year_from=2019, year_to=2019))
    p, gen = pipeline(analyzer=analyzer)
    result = p.answer("2019년 인터뷰 보여줘")
    assert result.answer_type == "no_evidence" and result.answer == NO_TIME_MATCH_MESSAGE
    assert gen.calls == []
    assert result.trace.fixed_reply == "no_time_match"
    assert result.trace.retrieval["years"] == [2019, 2019]


def test_in_years():
    c = dated("x", "창업", "2023-05-10")
    assert in_years(c, None, None) and in_years(c, 2023, 2023) and in_years(c, 2022, None)
    assert not in_years(c, 2024, None) and not in_years(c, None, 2022)
    assert in_years(dated("x", "창업", None), None, None) and not in_years(dated("x", "창업", None), 2023, None)


# ---- 최신순 ----


def test_recent_orders_posts_by_date():
    p, _ = pipeline(recent_margin=0.5)
    found = p.retrieve("창업", career(recent=True))
    assert found.by_date is True
    docs = p.build_context(found)
    assert [d.source_id for d in docs] == ["y2026", "y2024", "y2023a"]  # 날짜가 늦은 순


def test_recent_keeps_only_posts_close_to_the_best():
    """주제와 먼 최신 글이 끼지 않게, 1등 점수에서 recent_margin 안쪽의 글만 후보로 둔다."""
    p, _ = pipeline(recent_margin=0.1)
    found = p.retrieve("창업", career(recent=True))
    assert sources(found) == {"y2022", "nodate"}  # 1.0 만 남고 0.71 은 빠진다


def test_pick_posts_by_date_still_reserves_tagged_seats():
    hits = [h for h in InMemoryVectorStore(list(POSTS)).search(FakeEmbedder().embed(["창업"])[0], 10)]
    picked = pick_posts(hits, 3, tagged_sources={"y2022"}, reserved=1, by_date=True)
    assert picked[0] == "y2022" and picked[1:] == ["y2026", "y2024"]


# ---- 정리 ----


def test_overview_passes_more_posts():
    p, _ = pipeline(overview_max_posts=4)
    found = p.retrieve("창업", career(overview=True))
    assert found.max_posts == 4
    assert len(p.build_context(found)) == 4
    assert len(p.build_context(p.retrieve("창업", career()))) == 3  # 평소에는 max_posts


def test_overview_with_years_keeps_overview_size():
    p, _ = pipeline(overview_max_posts=4)
    found = p.retrieve("창업", career(year_from=2023, overview=True))
    assert found.max_posts == 4 and found.by_date is False


def test_generator_message_carries_selection_and_overview():
    msg = build_user_message("2023년 인터뷰 정리해줘", [], career(year_from=2023, year_to=2023, overview=True))
    assert "<selection>2023년 인터뷰·글</selection>" in msg and "<overview/>" in msg
    assert "<selection>2022년~2024년 인터뷰·글</selection>" in format_selection(career(year_from=2022, year_to=2024))
    assert "<selection>2024년~ 인터뷰·글</selection>" in format_selection(career(year_from=2024))
    assert "최근" in format_selection(career(recent=True))


def test_retrieval_record_notes_conditions():
    p, _ = pipeline()
    intent = career(recent=True, overview=True)
    found = p.retrieve("창업", intent)
    record = retrieval_record(found, p.build_context(found), intent, False)
    assert record["recent"] is True and record["overview"] is True and record["years"] is None


# ---- 의도 분석 결과 정리 ----


def test_clean_time_conditions():
    r = IntentResult(intent="smalltalk", year_from=2023, recent=True, overview=True)
    clean_time_conditions(r)
    assert (r.year_from, r.year_to, r.recent, r.overview) == (None, None, False, False)

    r = career(year_from=2025, year_to=2023, recent=True)
    clean_time_conditions(r)
    assert (r.year_from, r.year_to, r.recent) == (2023, 2025, False)  # 거꾸로 된 범위는 바로잡고, 연도가 있으면 최신순은 끈다

    r = career(year_from=1990, year_to=3000)
    clean_time_conditions(r)
    assert (r.year_from, r.year_to) == (None, None)


def test_claude_analyzer_reads_time_fields_and_sends_today():
    payload = {"intent": "career_question", "has_greeting": False, "user_context": None, "confidence": "high",
               "year_from": 2023, "year_to": 2023, "recent": False, "overview": True}
    text = json.dumps(payload, ensure_ascii=False)
    messages = SimpleNamespace(kwargs=None)

    def create(**kwargs):
        messages.kwargs = kwargs
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=text)])

    messages.create = create
    analyzer = ClaudeIntentAnalyzer("claude-haiku-5-5", client=SimpleNamespace(messages=messages))
    result = analyzer.analyze("2023년 인터뷰 정리해줘")
    assert (result.year_from, result.year_to, result.overview) == (2023, 2023, True)
    assert f"<today>{date.today().isoformat()}</today>" in messages.kwargs["messages"][0]["content"]
    schema = messages.kwargs["output_config"]["format"]["schema"]
    assert {"year_from", "year_to", "recent", "overview"} <= set(schema["required"])


# ---- 주제 없는 질문 ("최근 인터뷰 정리해줘") ----


def test_topic_free_recent_picks_newest_posts_regardless_of_similarity():
    """주제 없는 질문은 유사도가 고르게 퍼져서, 유사도로 거르면 최근 글이 빠진다 → 날짜로만 고른다."""
    p, _ = pipeline(recent_margin=0.1)
    found = p.retrieve("창업", career(recent=True, topic_free=True))
    docs = p.build_context(found)
    assert [d.source_id for d in docs] == ["y2026", "y2024", "y2023b"]  # 유사도 0 인 2023년 글도 날짜로 들어온다


def test_topic_free_with_years_takes_all_posts_of_that_year():
    p, _ = pipeline()
    found = p.retrieve("창업", career(year_from=2023, year_to=2023, topic_free=True))
    assert sources(found) == {"y2023a", "y2023b"} and found.by_date is True


def test_topic_free_is_cleared_without_time_condition_or_with_tags():
    r = career(topic_free=True)
    clean_time_conditions(r)
    assert r.topic_free is False
    r = career(recent=True, topic_free=True, career_paths=["startup"])
    clean_time_conditions(r)
    assert r.topic_free is False
    r = career(recent=True, topic_free=True)
    clean_time_conditions(r)
    assert r.topic_free is True


def test_year_range_fills_from_post_list_when_search_cap_misses_that_year():
    """검색 함수는 50개까지만 돌려준다. 그 안에 그 해의 글이 모자라면 글 목록에서 채운다 (없다고 답하지 않게)."""

    class CappedStore(InMemoryVectorStore):
        def search(self, vector, top_k, **kw):
            return super().search(vector, 1, **kw)  # 1등 하나만 (2022년 글)

    s = RagSettings(similarity_floor=0.1, max_posts=3)
    p = RagPipeline(FakeEmbedder(), CappedStore(list(POSTS)), FakeGenerator(answer_output([])), s)
    found = p.retrieve("창업", career(year_from=2023, year_to=2023))
    assert sources(found) == {"y2023a", "y2023b"}


def test_topic_free_skips_excluded_and_seen_posts():
    p, _ = pipeline()
    found = p.retrieve("창업", career(recent=True, topic_free=True), exclude_sources={"y2026"})
    assert "y2026" not in sources(found)
    assert [d.source_id for d in p.build_context(found)][0] == "y2024"


def test_sources_in_period_in_memory():
    store = InMemoryVectorStore(list(POSTS))
    assert store.sources_in_period(None, None, 3) == ["y2026", "y2024", "y2023b"]
    assert store.sources_in_period(2023, 2023, 10) == ["y2023b", "y2023a"]
    assert "nodate" not in store.sources_in_period(None, None, 10)
