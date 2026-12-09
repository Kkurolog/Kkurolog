"""
"여기까지예요"(이어지는 질문에 더 전할 이야기가 없음) 답 아래의 멘토 추천:
앞 답변에 나온 선배(가리켰으면 그 선배)가 간 길·분야를 멘토 추천에 넘긴다 (pipeline.no_more_mentor_query).
진짜 API 는 부르지 않는다.
"""

from app.rag.adapter import to_ask_response
from app.rag.conditions import split_mentor_query
from app.rag.intent import IntentResult
from app.rag.models import GeneratorOutput
from tests.test_pointing import pipeline, post


def tagged(source_id, text, paths, fields=()):
    return post(source_id, text).model_copy(update={"career_paths": list(paths), "career_fields": list(fields)})


# 앞 답변에 a(국내 대학 · 이공계)와 b(창업)가 나왔다
POSTS = [tagged("a", "대학 이야기", ["domestic_university"], ["science_engineering"]), tagged("b", "창업 이야기", ["startup"])]
NOTHING = GeneratorOutput(answer_type="no_evidence", headline="")


class FollowUp:
    """이어지는 질문으로 판정하는 가짜 의도 분석."""

    def analyze(self, question, previous_question=None):
        return IntentResult(intent="career_question", standalone_question=question, is_follow_up=True)


def test_no_more_passes_the_previous_seniors_paths_to_mentor_recommendation():
    p, _ = pipeline(NOTHING, posts=POSTS, analyzer=FollowUp())
    result = p.answer("그 뒤에는 어떻게 됐어?", previous_question="대학 창업 이야기", previous_source_ids=["a", "b"])
    assert result.no_more is True and result.trace.fixed_reply == "no_more"
    asked, extra = split_mentor_query(result.mentor_query)
    assert asked == "그 뒤에는 어떻게 됐어?"
    assert extra == "대학 진학 창업"  # 앞 답변의 두 선배가 간 길
    res = to_ask_response(result)
    # 근거 부족 답의 모양은 그대로다: 멘토를 찾는 답(show_mentors)이 되지 않는다
    assert res.no_more is True and res.has_enough_evidence is False and res.show_mentors is False
    assert res.mentor_query == result.mentor_query and res.sources == []


def test_pointed_senior_only_gives_that_seniors_paths():
    """ "선배 B는?"에 더 전할 이야기가 없으면, 선배 B(창업)와 닮은 멘토만 찾게 한다."""
    p, _ = pipeline(NOTHING, posts=POSTS)
    result = p.answer("선배 B는 요즘 뭐 해?", previous_question="대학 창업 이야기", previous_source_ids=["a", "b"])
    assert result.no_more is True
    _, extra = split_mentor_query(result.mentor_query)
    assert extra == "창업"


def test_no_previous_posts_means_no_mentor_query():
    p, _ = pipeline(NOTHING, posts=POSTS, analyzer=FollowUp())
    result = p.answer("그 뒤에는 어떻게 됐어?", previous_question="대학 창업 이야기")
    assert result.no_more is True and result.mentor_query is None


def test_plain_no_evidence_has_no_mentor_query():
    """처음 묻는 질문의 근거 부족 답은 그대로다 (학생의 말로 멘토를 추천받는다)."""
    p, _ = pipeline(NOTHING, posts=POSTS)
    result = p.answer("대학 이야기", previous_source_ids=["a", "b"])
    assert result.no_more is False and result.mentor_query is None


def test_unreadable_previous_post_does_not_break_the_reply():
    p, _ = pipeline(NOTHING, posts=POSTS, analyzer=FollowUp())

    def broken(source_id, indices):
        raise RuntimeError("DB 연결 끊김")

    result_before = p.answer("그 뒤에는?", previous_question="대학 이야기", previous_source_ids=["zzz"])
    assert result_before.no_more is True and result_before.mentor_query is None  # 없는 글
    p.store.get_chunks = broken
    result = p.answer("그 뒤에는?", previous_question="대학 이야기", previous_source_ids=["a"])
    assert result.no_more is True and result.mentor_query is None and result.failed is False
