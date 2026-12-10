"""이어지는 질문에서 학생이 "~말고"로 뺀 주제를 놓치지 않는다.

"요리 말고 그냥 휴학한 선배"는 검색이 '요리'로 끌려가지 않게 "휴학한 선배의 이야기를 알려줘"로 고쳐 쓴다.
그러면 고쳐 쓴 질문에는 '요리'가 없어서, 답변 모델은 학생이 요리를 뺐다는 것을 알 수 없다.
학생이 실제로 한 말에서 뺀 주제를 찾아 답변 모델에 <excluded> 로 알린다. (문장은 모두 지어낸 것이다.)
"""

from app.rag.conditions import put_aside_words
from app.rag.generator import build_user_message, format_excluded
from app.rag.intent import IntentResult, add_put_aside
from tests.test_intent import pipeline_with


def test_put_aside_words_finds_the_topic_before_malgo():
    assert put_aside_words("요리 말고 그냥 휴학한 선배") == ["요리"]
    assert put_aside_words("요리 분야 빼고 휴학한 선배") == ["요리"]
    assert put_aside_words("IT 쪽 제외하고 알려줘") == ["IT"]
    assert put_aside_words("요리 말고, 체육 말고 다른 선배") == ["요리", "체육"]


def test_put_aside_words_ignores_pointing_words_and_plain_messages():
    assert put_aside_words("그거 말고 다른 선배") == []  # 주제가 아니라 앞 내용을 가리키는 말
    assert put_aside_words("그 선배 말고 다른 사람") == []
    assert put_aside_words("더 자세히 알려줘") == []


def test_add_put_aside_keeps_tagged_fields_as_tags_and_others_as_words():
    result = IntentResult(intent="career_question", career_fields=["design_art", "dev_it"])
    add_put_aside(result, "디자인 말고 개발 쪽 선배는?")
    assert result.exclude_career_fields == ["design_art"]
    assert result.career_fields == ["dev_it"]  # 뺀 분야는 찾는 태그에서도 뺀다
    assert format_excluded(result).count("디자인") == 1  # 태그 이름과 낱말을 두 번 적지 않는다

    result = IntentResult(intent="career_question")
    add_put_aside(result, "요리 말고 그냥 휴학한 선배")
    assert result.exclude_words == ["요리"]
    assert format_excluded(result) == "<excluded>요리</excluded>\n\n"


def test_add_put_aside_leaves_other_intents_alone():
    result = IntentResult(intent="smalltalk")
    add_put_aside(result, "요리 말고 다른 얘기")
    assert result.exclude_words == [] and format_excluded(result) == ""


def test_excluded_word_is_escaped_in_the_answer_prompt():
    result = IntentResult(intent="career_question", exclude_words=["a<b"])
    assert "<excluded>a&lt;b</excluded>" in build_user_message("질문", [], result)


def test_follow_up_passes_the_put_aside_topic_to_the_answer_model():
    """고쳐 쓴 질문에는 '갭이어'가 없지만, 답변 모델은 학생이 갭이어를 뺐다는 것을 받는다."""
    intent = IntentResult(intent="career_question", standalone_question="창업 대학 선배 이야기를 알려줘")
    p, gen, _ = pipeline_with(intent)
    result = p.answer("갭이어 말고 그냥 창업 대학 선배", previous_question="갭이어 보낸 창업 대학 선배 있어?")
    assert result.answer_type == "answer"
    assert gen.calls[0][0] == "창업 대학 선배 이야기를 알려줘"  # 검색·답변은 고쳐 쓴 질문으로
    assert gen.intents[0].exclude_words == ["갭이어"]


def test_a_new_question_does_not_get_put_aside_words():
    """이어지는 질문이 아니면 학생의 말이 그대로 답변 모델에 가므로 따로 덧붙이지 않는다."""
    p, gen, _ = pipeline_with(IntentResult(intent="career_question"))
    p.answer("갭이어 말고 그냥 창업 대학 선배")
    assert gen.intents[0].exclude_words == []
