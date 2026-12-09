"""
한 대화 안에서는 같은 글에 같은 선배 라벨을 쓴다 (app/rag/pointing.py label_map·labels_for_posts, cards.apply_senior_labels).
화면이 이 대화에서 글마다 보여 준 라벨(senior_labels)을 보낸다. 진짜 API 는 부르지 않는다.
"""

from app.rag.adapter import to_ask_response
from app.rag.models import GeneratorOutput
from app.rag.pointing import label_map, labels_for_posts, pointed_seniors
from tests.test_pointing import output_citing, pipeline, post
from tests.test_rag_pipeline import card

# 첫 답변에 a(선배 A)·b(선배 B)·c(선배 C)가 나왔다
SHOWN_LABELS = [("a", "선배 A"), ("b", "선배 B"), ("c", "선배 C")]
# 가짜 검색은 창업·대학·갭이어·포트폴리오 낱말만 본다 (tests/test_rag_pipeline.py VOCAB)
POSTS = [post("a", "대학 이야기"), post("b", "창업 이야기"), post("c", "갭이어 포트폴리오"), post("d", "갭이어 이야기")]


def labels_of(result):
    res = to_ask_response(result)
    return [(c.sources[0].interview_id, c.senior_label) for c in res.structured.cards]


# ---- 규칙 ----


def test_label_map_keeps_first_label_and_drops_bad_shapes():
    pairs = [("a", "선배 A"), ("a", "선배 Z"), ("b", "별명"), ("", "선배 B"), ("c", "선배 AB"), ("d", "선배 D")]
    assert label_map(pairs) == {"a": "선배 A", "d": "선배 D"}
    assert label_map(None) == {} and label_map([]) == {}


def test_shown_posts_keep_labels_and_new_posts_get_unused_letters():
    known = {"a": "선배 A", "b": "선배 B", "c": "선배 C"}
    assert labels_for_posts(["c", "x", "y"], known) == {"c": "선배 C", "x": "선배 D", "y": "선배 E"}
    # 예전 대화: 서로 다른 글이 같은 라벨을 가졌다면 한 답 안에서는 겹치지 않게 뒤의 글에 새 글자를 준다
    assert labels_for_posts(["a", "b"], {"a": "선배 A", "b": "선배 A"}) == {"a": "선배 A", "b": "선배 B"}


def test_no_letters_left_means_start_over():
    known = {f"s{i}": f"선배 {chr(ord('A') + i)}" for i in range(26)}
    assert labels_for_posts(["s3"], known) == {"s3": "선배 D"}  # 보여 준 글만이면 그대로
    assert labels_for_posts(["s3", "new"], known) is None  # 새 글에 줄 글자가 없다


# ---- 흐름: 같은 글 = 같은 라벨 ----


def test_same_post_keeps_its_label_in_a_later_answer():
    """앞에서 '선배 C'였던 글이 새 질문의 답에 다시 나오면 '선배 C'다. 처음 나오는 글은 안 쓴 글자(D)를 받는다."""
    p, gen = pipeline(output_citing("c", "d", text="선배 C와 선배 D가 그렇게 했대요."), posts=POSTS)
    result = p.answer("갭이어 포트폴리오 이야기", senior_labels=SHOWN_LABELS)
    assert [(d.source_id, d.label) for d in gen.calls[0][1]] == [("c", "선배 C"), ("d", "선배 D")]
    assert labels_of(result) == [("c", "선배 C"), ("d", "선배 D")]
    assert [s.senior_label for s in to_ask_response(result).sources] == ["선배 C", "선배 D"]
    assert to_ask_response(result).structured.headline == "선배 C와 선배 D가 그렇게 했대요."
    assert result.trace.retrieval["pinned"] is False


def test_new_posts_get_letters_in_shown_order():
    """새 글이 둘이면 화면에 보이는 순서대로 안 쓴 글자를 받는다 (본문 속 라벨도 같이 바뀐다)."""
    posts = [post("a", "대학 이야기"), post("x", "창업 창업 창업"), post("y", "창업 창업")]
    # 답변 모델에는 x(선배 B)·y(선배 C) 순서로 넘어가지만, 모델은 y 카드를 먼저 썼다
    output = GeneratorOutput(
        answer_type="answer",
        headline="선배 C가 먼저, 선배 B가 나중에 했대요.",
        cards=[card("y 길", ("해 봤대요.", ["y-01"])), card("x 길", ("해 봤대요.", ["x-01"]))],
    )
    p, gen = pipeline(output, posts=posts)
    result = p.answer("창업 이야기", senior_labels=[("a", "선배 A")])
    assert [(d.source_id, d.label) for d in gen.calls[0][1]] == [("x", "선배 B"), ("y", "선배 C")]
    assert labels_of(result) == [("y", "선배 B"), ("x", "선배 C")]
    assert to_ask_response(result).structured.headline == "선배 B가 먼저, 선배 C가 나중에 했대요."


def test_unused_post_does_not_take_a_shown_label():
    """넘긴 글 가운데 답에 안 쓰인 새 글이 있어도, 쓰인 글의 라벨은 이미 보여 준 라벨과 겹치지 않는다."""
    posts = [post("a", "창업"), post("x", "창업 창업 창업"), post("y", "창업 창업")]
    p, _ = pipeline(output_citing("y", "a", text="선배 C와 선배 A 이야기예요."), posts=posts)
    result = p.answer("창업 이야기", senior_labels=[("a", "선배 A")])
    assert labels_of(result) == [("y", "선배 B"), ("a", "선배 A")]
    assert to_ask_response(result).structured.headline == "선배 B와 선배 A 이야기예요."


def test_first_answer_still_starts_from_a():
    p, _ = pipeline(output_citing("b", "c", text="선배 A와 선배 B 이야기예요."), posts=POSTS)
    result = p.answer("창업 갭이어 포트폴리오 이야기")
    assert [label for _, label in labels_of(result)] == ["선배 A", "선배 B"]


def test_pointing_finds_a_senior_from_an_earlier_answer():
    """ "선배 A"가 바로 앞 답변에는 없고 두 답변 전에 있었다 → 대화 전체의 라벨로 찾는다."""
    known = label_map(SHOWN_LABELS)
    assert [s.source_id for s in pointed_seniors("선배 A는 뭐 했어?", ["c"], ["선배 C"], known)] == ["a"]
    # 바로 앞 답변에 있는 선배가 먼저다
    assert [s.source_id for s in pointed_seniors("선배 C는?", ["c"], ["선배 C"], {"z": "선배 C"})] == ["c"]
    p, gen = pipeline(output_citing("a", text="선배 A는 그렇게 했대요."), posts=POSTS)
    result = p.answer(
        "선배 A는 뭐 했어?", previous_source_ids=["c"], previous_source_labels=["선배 C"], senior_labels=SHOWN_LABELS
    )
    assert [(d.source_id, d.label) for d in gen.calls[0][1]] == [("a", "선배 A")]
    assert labels_of(result) == [("a", "선배 A")] and result.trace.retrieval["pinned"] is True


def test_pointed_senior_keeps_label_without_conversation_labels():
    """예전 화면(senior_labels 를 보내지 않음): 가리킨 선배는 지금처럼 앞 답변의 라벨 그대로."""
    p, _ = pipeline(output_citing("c"), posts=POSTS)
    result = p.answer("선배 C는 창업했어?", previous_source_ids=["a", "b", "c"])
    assert labels_of(result) == [("c", "선배 C")]


# ---- API ----


def test_ask_passes_senior_labels_to_the_pipeline(monkeypatch):
    from fastapi.testclient import TestClient

    from app import config
    from app.main import app
    from app.rag.models import RagAnswer
    from app.services import answer as answer_service

    class Spy:
        kwargs: dict = {}

        def answer(self, question, **kwargs):
            Spy.kwargs = kwargs
            return RagAnswer(answer_type="answer", answer="답")

    monkeypatch.setattr(config, "RAG_ENABLED", True)
    monkeypatch.setattr(answer_service, "_pipeline", Spy())
    client = TestClient(app)
    body = {"question": "자동차 이야기", "senior_labels": [{"source_id": "c", "label": "선배 C"}]}
    assert client.post("/ask", json=body).status_code == 200
    assert Spy.kwargs["senior_labels"] == [("c", "선배 C")]
    assert client.post("/ask", json={"question": "자동차 이야기"}).status_code == 200  # 안 보내도 된다 (예전 화면)
    assert Spy.kwargs["senior_labels"] == []
    # 너무 긴 라벨·너무 많은 개수는 받지 않는다
    long_label = {"question": "q", "senior_labels": [{"source_id": "c", "label": "선배 " + "C" * 20}]}
    too_many = {"question": "q", "senior_labels": [{"source_id": f"s{i}", "label": "선배 A"} for i in range(61)]}
    assert client.post("/ask", json=long_label).status_code == 422
    assert client.post("/ask", json=too_many).status_code == 422
