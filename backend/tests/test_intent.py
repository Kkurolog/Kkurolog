"""1차 의도 분석 (app/rag/intent.py): 인사·자기소개·질문이 섞인 말을 어떻게 가르는지."""

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.rag.adapter import to_ask_response
from app.rag.config import RagSettings
from app.rag.generator import build_user_message
from app.rag.intent import (
    ABOUT,
    ABOUT_NOTICE,
    ABOUT_SERVICE_MESSAGE,
    BANNED_TECH_TERMS,
    INTRO_MESSAGE,
    SMALLTALK_MESSAGE,
    UNCLEAR_MESSAGE,
    ClaudeIntentAnalyzer,
    IntentResult,
    about_message,
    fast_path_intent,
    fixed_reply_for,
    template_for,
)
from app.rag.pipeline import RagPipeline
from app.rag.store import InMemoryVectorStore
from tests.test_rag_pipeline import CHUNKS, FakeEmbedder, FakeGenerator, answer_output

client = TestClient(app)


# ---- 빠른 경로: 입력 전체가 인사말일 때만 ----


@pytest.mark.parametrize("text", ["안녕", "안녕하세요", "하이", "hi", "Hi!", "ㅎㅇ", "ㅎㅇㅎㅇ", "방가", " 반가워~ "])
def test_fast_path_catches_greeting_only(text):
    result = fast_path_intent(text)
    assert result is not None and result.intent == "greeting" and result.has_greeting is True


@pytest.mark.parametrize(
    "text",
    [
        "안녕 나는 18살이고 창업 준비해. 창업한 선배 있어?",  # 인사 + 자기소개 + 질문 → LLM 이 판단
        "창업한 선배는 누구야?",  # '누구야'가 있어도 자기소개 요청이 아니다
        "넌 누구야?",  # 목록에 없는 말은 LLM 으로
        # ("안녕히 계세요"는 2026-12-02부터 규칙이 작별(bye) 인사로 잡는다 → tests/test_greeting_rules.py)
    ],
)
def test_fast_path_passes_everything_else_to_llm(text):
    assert fast_path_intent(text) is None


# ---- 갈래별 고정 문구 ----


def test_template_for_each_intent():
    assert template_for(IntentResult(intent="greeting")) == INTRO_MESSAGE
    assert template_for(IntentResult(intent="about_service")) == ABOUT_SERVICE_MESSAGE
    assert template_for(IntentResult(intent="smalltalk")) == SMALLTALK_MESSAGE
    assert template_for(IntentResult(intent="unclear")) == UNCLEAR_MESSAGE
    assert template_for(IntentResult(intent="career_question")) is None


def test_low_confidence_does_not_change_the_reply():
    """
    확신이 낮아도 제 갈래의 문구로 답한다. 되묻기 문구는 unclear 일 때만.
    (예전에는 "너 gpt야?"·"ㅋㅋㅋ" 가 확신이 낮다는 이유로 "아직 방향이 잡히지 않아도 괜찮아요" 를 받았다)
    """
    assert template_for(IntentResult(intent="smalltalk", confidence="low")) == SMALLTALK_MESSAGE
    assert template_for(IntentResult(intent="greeting", confidence="low")) == INTRO_MESSAGE
    about = fixed_reply_for(IntentResult(intent="about_service", about_aspect="what", confidence="low"))
    assert about.text == ABOUT_SERVICE_MESSAGE and about.about_aspect == "what"
    assert template_for(IntentResult(intent="unclear", confidence="low")) == UNCLEAR_MESSAGE
    assert template_for(IntentResult(intent="career_question", confidence="low")) is None


def test_about_what_says_answers_are_written_by_ai():
    """ "이거 AI 가 쓰는 거야?" 같은 질문이 what 으로 오므로, 소개 문구가 그 답을 담고 있어야 한다."""
    assert "AI가" in ABOUT["what"].body


# ---- 파이프라인 분기 ----


class FakeAnalyzer:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def analyze(self, question, previous_question=None):
        self.calls.append(question)
        self.previous = previous_question
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def pipeline_with(result, output=None):
    gen = FakeGenerator(output or answer_output(["p1-02"]))
    analyzer = FakeAnalyzer(result)
    p = RagPipeline(FakeEmbedder(), InMemoryVectorStore(CHUNKS), gen, RagSettings(similarity_floor=0.5), analyzer)
    return p, gen, analyzer


def test_greeting_ends_with_intro_and_skips_search_and_claude():
    p, gen, _ = pipeline_with(IntentResult(intent="greeting", has_greeting=True))
    result = p.answer("ㅎㅇ 처음 왔어")
    assert result.answer == INTRO_MESSAGE and result.intent == "greeting"
    assert result.sources == [] and gen.calls == []
    res = to_ask_response(result)
    assert res.has_enough_evidence is True  # false 면 화면이 '멘토 찾아보기'로 바뀐다
    assert res.answer_type == "off_topic" and res.intent == "greeting"


def test_greeting_plus_question_is_answered_not_replaced_by_intro():
    """인사 + 자기소개 + 질문이 한 문장에 있어도 질문이 사라지지 않는다."""
    intent = IntentResult(intent="career_question", has_greeting=True, user_context="18세, 창업 준비 중")
    p, gen, _ = pipeline_with(intent)
    result = p.answer("안녕 나는 18살이고 창업 준비해. 창업 대학 선배 있어?")
    assert result.answer_type == "answer" and result.answer != INTRO_MESSAGE
    assert result.intent == "career_question" and result.user_context == "18세, 창업 준비 중"
    assert gen.intents[0] is intent  # 답변을 쓰는 모델에게 인사 여부·학생 상황이 넘어간다
    assert to_ask_response(result).user_context == "18세, 창업 준비 중"


def test_analyzer_failure_falls_back_to_normal_answer():
    for broken in (None, TimeoutError("의도 분석 시간 초과")):
        p, gen, _ = pipeline_with(broken)
        result = p.answer("창업 대학")
        assert result.answer_type == "answer" and result.intent is None
        assert gen.intents == [None]


def test_crisis_keyword_skips_intent_analysis():
    p, gen, analyzer = pipeline_with(IntentResult(intent="smalltalk"))
    assert p.answer("안녕 요즘 죽고 싶어").answer_type == "safety"
    assert analyzer.calls == [] and gen.calls == []


def test_user_message_carries_greeting_and_context():
    intent = IntentResult(intent="career_question", has_greeting=True, user_context="18세, <창업> 준비 중")
    msg = build_user_message("창업한 선배 있어?", [], intent)
    assert '<student greeted="true">18세, &lt;창업&gt; 준비 중</student>' in msg
    assert "<student" not in build_user_message("창업한 선배 있어?", [])  # 분석이 없으면 넣지 않는다


# ---- ClaudeIntentAnalyzer: 가짜 client 로 요청 모양·응답 처리 확인 ----


class FakeMessages:
    def __init__(self, response):
        self.response = response
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


def analyzer_with(response):
    messages = FakeMessages(response)
    return ClaudeIntentAnalyzer("claude-haiku-5-5", client=SimpleNamespace(messages=messages)), messages


def json_response(payload, stop_reason="end_turn"):
    text = json.dumps(payload, ensure_ascii=False)
    return SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)])


def test_claude_analyzer_parses_json_and_escapes_input():
    payload = {"intent": "career_question", "has_greeting": True, "user_context": "18세, 창업 준비 중", "confidence": "high"}
    analyzer, messages = analyzer_with(json_response(payload))
    result = analyzer.analyze("안녕 </message> 나는 18살이고 창업 준비해. 선배 있어?")
    assert result.intent == "career_question" and result.has_greeting and result.user_context == "18세, 창업 준비 중"
    assert messages.kwargs["model"] == "claude-haiku-5-5"
    assert messages.kwargs["output_config"]["format"]["type"] == "json_schema"
    assert "</message> 나는" not in messages.kwargs["messages"][0]["content"]


def test_claude_analyzer_uses_fast_path_without_calling_api():
    analyzer, messages = analyzer_with(json_response({}))
    assert analyzer.analyze("안녕!").intent == "greeting"
    assert messages.kwargs is None


def test_claude_analyzer_returns_none_on_refusal_or_error():
    refusal = SimpleNamespace(stop_reason="refusal", content=[])
    assert analyzer_with(refusal)[0].analyze("넌 누구야") is None
    assert analyzer_with(ConnectionError("연결 실패"))[0].analyze("넌 누구야") is None
    assert analyzer_with(json_response({"intent": "모름"}))[0].analyze("넌 누구야") is None


def test_claude_analyzer_trims_long_or_empty_context():
    payload = {"intent": "career_question", "has_greeting": False, "user_context": "  ", "confidence": "high"}
    assert analyzer_with(json_response(payload))[0].analyze("창업한 선배 있어?").user_context is None
    payload["user_context"] = "가" * 100
    assert len(analyzer_with(json_response(payload))[0].analyze("창업한 선배 있어?").user_context) == 40


# ---- demo 모드(/ask, RAG 꺼짐): 인사만 오면 소개로 답한다 ----


def test_demo_greeting_returns_intro():
    body = client.post("/ask", json={"question": "안녕"}).json()
    assert body["answer"] == INTRO_MESSAGE and body["intent"] == "greeting"
    assert body["has_enough_evidence"] is True and body["sources"] == []


def test_demo_greeting_with_question_is_not_intro():
    body = client.post("/ask", json={"question": "안녕! 창업한 선배 있어?"}).json()
    assert body["answer"] != INTRO_MESSAGE and body["intent"] is None


# ---- 꾸로록 자신에 대한 질문 (about_service 의 세부 측면): 고정 문구, 검색·LLM 없음 ----

ASPECTS = [
    "what", "name", "why", "story", "survey", "difference", "goal", "stage", "who", "who_team", "who_detail", "data",
    "trust", "privacy", "privacy_who", "contact",
]


def test_every_aspect_is_known_to_schema_api_and_classifier():
    """측면을 추가하면 응답 형식(schemas.AboutAspect)·분류 모델의 선택지(INTENT_SCHEMA)에도 있어야 한다."""
    from typing import get_args

    from app import schemas
    from app.rag import intent as intent_module

    assert sorted(get_args(schemas.AboutAspect)) == sorted(ASPECTS)
    assert sorted(get_args(intent_module.AboutAspect)) == sorted(ASPECTS)
    assert sorted(intent_module.INTENT_SCHEMA["properties"]["about_aspect"]["anyOf"][0]["enum"]) == sorted(ASPECTS)


# ---- 질문 저장에 대한 안내 (실제 동작과 같아야 한다: 질문·답변을 이름 없이 저장, 운영팀이 볼 수 있음) ----


def test_privacy_text_says_questions_are_stored_without_names():
    text = about_message("privacy")
    assert "이름 없이 저장" in text and "답변 품질을 높이는 데에만" in text
    assert "누가 물었는지는 알 수 없어요" in text
    # 예전 문구(저장하지 않는다, 아무도 못 본다)가 남아 있으면 안 된다
    assert not [w for w in ["저장하지 않", "쌓지 않", "볼 수 없", "선생님"] if w in text]
    # 평소 안내에는 누가 보는지를 적지 않는다 (직접 물었을 때만 privacy_who 로 답한다)
    assert "운영팀" not in text
    # AI 모델을 학습시키는 것이 아니므로 그렇게 읽히는 말을 쓰지 않는다
    assert "학습" not in text and "모델 성능" not in text


def test_who_sees_answer_is_honest():
    text = about_message("privacy_who")
    assert "운영팀이 확인할 수 있어요" in text  # 사실대로 답한다
    assert not [w for w in ["아무도", "볼 수 없", "보지 않", "선생님"] if w in text]  # "아무도 안 본다"고 답하지 않는다
    # 지켜보는 사람이 있다고 읽히면 안 된다: 급하면 어른에게 가라는 안내가 함께 나간다
    assert "실시간으로 지켜보는 건 아니에요" in text and "믿을 수 있는 어른" in text


def test_who_sees_question_gets_its_own_reply_through_the_pipeline():
    p, gen, _ = pipeline_with(IntentResult(intent="about_service", about_aspect="privacy_who"))
    res = to_ask_response(p.answer("이거 누가 봐?"))
    assert gen.calls == [] and res.about_aspect == "privacy_who"
    assert "운영팀이 확인할 수 있어요" in res.answer and "볼 수 없" not in res.answer


def test_about_has_every_aspect_with_two_follow_ups():
    assert sorted(ABOUT) == sorted(ASPECTS)
    for entry in ABOUT.values():
        assert len(entry.follow_ups) == 2


@pytest.mark.parametrize("aspect", ASPECTS)
def test_about_text_rules(aspect):
    text = about_message(aspect)
    # 선배 글이 아니라 꾸로록이 하는 말이라는 표시로 끝난다
    assert text.endswith(ABOUT_NOTICE)
    # 다음에 물어볼 예시가 글에 들어 있다 (설명만 하고 끝내지 않는다)
    assert all(q in text for q in ABOUT[aspect].follow_ups)
    # 기술 용어·변명·자랑을 쓰지 않는다
    assert not [w for w in BANNED_TECH_TERMS if w in text]
    assert not [w for w in ["아직 부족", "죄송", "최고의", "혁신적"] if w in text]


@pytest.mark.parametrize("aspect", ASPECTS)
def test_about_question_skips_search_and_claude(aspect):
    intent = IntentResult(intent="about_service", about_aspect=aspect)
    p, gen, _ = pipeline_with(intent)
    result = p.answer("왜 만든 거야?")
    assert gen.calls == []  # 답변 생성 모델을 부르지 않는다 (검색도 그 앞에서 끝난다)
    assert result.answer == about_message(aspect) and result.sources == [] and result.structured is None
    res = to_ask_response(result)
    assert res.intent == "about_service" and res.about_aspect == aspect
    assert res.follow_ups == ABOUT[aspect].follow_ups
    assert res.sources == [] and res.has_enough_evidence is True  # 선배 글처럼 출처를 붙이지 않는다


def test_about_without_aspect_falls_back_to_what():
    reply = fixed_reply_for(IntentResult(intent="about_service"))
    assert reply.about_aspect == "what" and reply.text == ABOUT_SERVICE_MESSAGE


def test_other_fixed_replies_have_no_about_fields():
    for intent in ("greeting", "smalltalk", "unclear"):
        reply = fixed_reply_for(IntentResult(intent=intent))
        assert reply.about_aspect is None and reply.follow_ups == []
    assert fixed_reply_for(IntentResult(intent="career_question")) is None


def test_claude_analyzer_keeps_aspect_only_for_about_service():
    payload = {"intent": "about_service", "about_aspect": "why", "has_greeting": True, "user_context": None, "confidence": "high"}
    result = analyzer_with(json_response(payload))[0].analyze("안녕 왜 만든 거야?")
    assert result.about_aspect == "why" and result.has_greeting is True
    payload = {**payload, "intent": "career_question"}
    assert analyzer_with(json_response(payload))[0].analyze("창업한 선배 있어?").about_aspect is None


# ---- 고정 문구 안의 한 문장 강조 ----


def test_about_what_emphasizes_the_closing_question():
    """자기소개의 마지막 질문을 화면에서 굵게 보여 준다. 글에는 강조 기호를 넣지 않고 '어느 문장인지'만 따로 보낸다."""
    reply = fixed_reply_for(IntentResult(intent="about_service", about_aspect="what"))
    assert reply.emphasis == "오늘은 어떤 고민부터 이야기해 볼까요?"
    assert reply.emphasis in reply.text and "**" not in reply.text
    p, _, _ = pipeline_with(IntentResult(intent="about_service", about_aspect="what"))
    assert to_ask_response(p.answer("자기소개")).emphasis == reply.emphasis


def test_emphasis_sentence_always_exists_in_the_text():
    for aspect, entry in ABOUT.items():
        if entry.emphasis:
            assert entry.emphasis in about_message(aspect), aspect
    # 강조할 문장이 없는 답변은 null
    assert fixed_reply_for(IntentResult(intent="greeting")).emphasis is None
    p, _, _ = pipeline_with(IntentResult(intent="about_service", about_aspect="why"))
    assert to_ask_response(p.answer("왜 만들었어")).emphasis is None


# ---- 리뷰 반영: 돌려 말한 위기 표현, 이어지는 질문 ----


def test_safety_concern_wins_over_fixed_templates():
    """잡담으로 분류됐어도 안전이 걱정되는 말이면 밝은 잡담 문구가 아니라 상담 안내가 나간다."""
    from app.services.answer import SAFETY_MESSAGE

    for intent in ("smalltalk", "unclear", "career_question", "greeting"):
        p, gen, _ = pipeline_with(IntentResult(intent=intent, emotional_state="T0"))
        result = p.answer("요즘 다 그만두고 싶어")
        assert result.answer_type == "safety" and result.answer == SAFETY_MESSAGE
        assert gen.calls == []  # 검색·답변 모델을 부르지 않는다
        assert to_ask_response(result).has_enough_evidence is True  # 안내 문구가 화면에 보여야 한다


def test_follow_up_uses_standalone_question_for_search_and_answer():
    intent = IntentResult(intent="career_question", standalone_question="창업 대학 선배 이야기를 더 자세히 알려줘")
    p, gen, analyzer = pipeline_with(intent)
    result = p.answer("더 자세히 알려줘", previous_question="창업 대학 선배 있어?")
    assert analyzer.calls == ["더 자세히 알려줘"] and analyzer.previous == "창업 대학 선배 있어?"
    assert result.answer_type == "answer"
    assert gen.calls[0][0] == "창업 대학 선배 이야기를 더 자세히 알려줘"  # 고쳐 쓴 질문으로 답한다


def test_previous_question_goes_into_prompt_escaped_and_schema_has_new_fields():
    payload = {
        "intent": "career_question",
        "has_greeting": False,
        "user_context": None,
        "confidence": "high",
        "emotional_state": "none",
        "feeling": None,
        "standalone_question": "창업한 선배 이야기를 더 자세히 알려줘",
    }
    analyzer, messages = analyzer_with(json_response(payload))
    result = analyzer.analyze("더 자세히 알려줘", "창업한 <선배> 있어?")
    content = messages.kwargs["messages"][0]["content"]
    assert content.startswith("<previous>창업한 &lt;선배&gt; 있어?</previous>")
    assert "<message>더 자세히 알려줘</message>" in content
    assert result.standalone_question == "창업한 선배 이야기를 더 자세히 알려줘"
    schema = messages.kwargs["output_config"]["format"]["schema"]
    assert {"emotional_state", "feeling", "standalone_question"} <= set(schema["required"])


def test_standalone_question_that_only_repeats_the_message_is_a_new_question():
    """분류 모델이 새 질문을 그대로 옮겨 적어 오면 이어지는 질문으로 보지 않는다 (앞 대화를 끌고 가지 않게)."""
    payload = {"intent": "career_question", "standalone_question": "유학 간 선배  있어 ?", "wants_other": True}
    analyzer, _ = analyzer_with(json_response(payload))
    result = analyzer.analyze("유학 간 선배 있어?", "창업한 선배 있어?")
    assert result.standalone_question is None
    assert result.wants_other is False  # 이어지는 질문이 아니면 '다른 선배 찾기'도 아니다


def test_standalone_question_that_adds_the_previous_topic_is_kept():
    payload = {"intent": "career_question", "standalone_question": "창업한 선배는 힘든 점이 없었대?"}
    analyzer, _ = analyzer_with(json_response(payload))
    result = analyzer.analyze("힘든 점은 없었대?", "창업한 선배 있어?")
    assert result.standalone_question == "창업한 선배는 힘든 점이 없었대?"


def test_prompt_treats_a_message_as_a_new_question_by_default():
    from app.rag.intent import INTENT_SYSTEM_PROMPT

    assert "기본은 새 질문이다" in INTENT_SYSTEM_PROMPT
    assert "앞 질문의 분야·길·주제를 <message> 에 덧붙이지 않는다" in INTENT_SYSTEM_PROMPT
    assert "헷갈리면 새 질문(null)으로 둔다" in INTENT_SYSTEM_PROMPT
    # 진짜 이어지는 말의 기준(가리키는 말·대상이 빠진 말)은 남아 있다
    assert '"그 선배"' in INTENT_SYSTEM_PROMPT and '"더 자세히 알려줘"' in INTENT_SYSTEM_PROMPT


def test_standalone_question_is_dropped_without_previous_question():
    payload = {"intent": "unclear", "standalone_question": "지어낸 질문"}
    analyzer, messages = analyzer_with(json_response(payload))
    result = analyzer.analyze("더 자세히")
    assert result.standalone_question is None
    assert "<previous>" not in messages.kwargs["messages"][0]["content"]


def test_worry_examples_are_not_listed_as_smalltalk():
    from app.rag.intent import INTENT_SYSTEM_PROMPT

    smalltalk_line = next(line for line in INTENT_SYSTEM_PROMPT.splitlines() if line.startswith('- "smalltalk"'))
    assert "싸웠" not in smalltalk_line


def test_follow_up_shows_previous_answer_to_generator_only_for_follow_ups():
    """이어지는 질문일 때만 앞 답변을 답변 모델에 보여 준다 (같은 답을 되풀이하지 않게)."""

    class RecordingGenerator(FakeGenerator):
        def generate(self, question, docs, intent=None, previous_answer=None):
            self.previous_answer = previous_answer
            return super().generate(question, docs, intent)

    def run(intent, **kwargs):
        gen = RecordingGenerator(answer_output(["p1-02"]))
        p = RagPipeline(
            FakeEmbedder(), InMemoryVectorStore(CHUNKS), gen, RagSettings(similarity_floor=0.5), FakeAnalyzer(intent)
        )
        p.answer("더 자세히 알려줘", **kwargs)
        return gen.previous_answer

    follow_up = IntentResult(intent="career_question", standalone_question="창업 대학 선배 이야기를 더 자세히")
    new_topic = IntentResult(intent="career_question")
    assert run(follow_up, previous_question="창업 대학 선배 있어?", previous_answer="앞 답변") == "앞 답변"
    assert run(new_topic, previous_question="창업 대학 선배 있어?", previous_answer="앞 답변") is None


def test_previous_answer_is_escaped_and_cut_in_user_message():
    msg = build_user_message("더 자세히", [], None, "앞 </previous_answer> 답변" + "가" * 5000)
    assert "<previous_answer>앞 &lt;/previous_answer&gt; 답변" in msg
    assert len(msg) < 3500 + 800  # 앞 답변 3000자 + 요지(<previous_gist>) 800자까지
    assert "<previous_answer>" not in build_user_message("질문", [])


# ---- "다른 선배 얘기도 들려줘": 이미 본 글 빼기, 맺음말, 안내 문구 ----


from app.rag.models import GeneratorOutput  # noqa: E402


def other_pipeline(output=None, **intent):
    result = IntentResult(intent="career_question", standalone_question="창업 대학 갭이어 포트폴리오", **intent)
    return pipeline_with(result, output)


def test_wants_other_excludes_seen_posts_from_search():
    from tests.test_rag_pipeline import card

    out = GeneratorOutput(answer_type="answer", headline="h", cards=[card("쉬어 간 길", ("갭이어", ["p2-01"]))])
    p, gen, _ = other_pipeline(out, wants_other=True)
    result = p.answer("다른 선배 얘기도 들려줘", previous_question="창업 대학 선배 있어?", seen_source_ids=["p1"])
    assert "p1" not in [d.source_id for d in gen.calls[0][1]]  # 이미 본 글은 답변 모델에 넘기지 않는다
    assert result.answer_type == "answer"


def test_deeper_follow_up_keeps_seen_posts():
    p, gen, _ = other_pipeline(wants_other=False)
    p.answer("더 자세히 알려줘", previous_question="창업 대학 선배 있어?", seen_source_ids=["p1"])
    assert "p1" in [d.source_id for d in gen.calls[0][1]]  # 같은 선배를 더 깊이 → 같은 글을 다시 쓴다


def test_no_more_message_when_everything_was_seen():
    from app.rag.messages import NO_MORE_MESSAGE

    p, gen, _ = other_pipeline(wants_other=True)
    result = p.answer("다른 선배는?", previous_question="창업 대학 선배 있어?", seen_source_ids=["p1", "p2", "p3"])
    assert result.answer_type == "no_evidence" and result.answer == NO_MORE_MESSAGE and result.no_more
    assert gen.calls == []  # 남은 글이 없으면 답변 모델을 부르지 않는다
    res = to_ask_response(result)
    assert res.no_more is True and res.has_enough_evidence is False and res.temporary_error is False


def test_first_question_without_evidence_is_not_no_more():
    out = GeneratorOutput(answer_type="no_evidence")
    p, _, _ = pipeline_with(IntentResult(intent="career_question"), out)
    assert to_ask_response(p.answer("창업 대학")).no_more is False


def test_more_hint_is_added_only_when_unseen_posts_remain():
    from app.rag.messages import MORE_STORIES_HINT
    from app.rag.pipeline import with_more_hint

    assert with_more_hint("직접 만나 봐요. 다른 선배 이야기도 더 있어요.", False) == "직접 만나 봐요."
    assert with_more_hint("직접 만나 봐요.", True) == f"직접 만나 봐요. {MORE_STORIES_HINT}"
    assert with_more_hint(None, False) is None and with_more_hint(None, True) == MORE_STORIES_HINT
    # 본 글까지 합쳐 모두 보여 줬으면 붙이지 않는다
    p, _, _ = other_pipeline(wants_other=False)
    done = p.answer("더 자세히", previous_question="창업 대학 선배 있어?", seen_source_ids=["p1", "p2", "p3"])
    assert MORE_STORIES_HINT not in (done.structured.closing or "")


# ---- 감정·고민 입력의 단계적 대응 (T0~T5) ----
# 어떤 말이 어느 단계인지(T1~T5)는 모델이 고르므로 scripts/eval/intent_cases.json 으로 잰다.
# 여기서는 (1) T0 정규식, (2) 단계마다 어떤 답이 나가는지를 본다.

import re  # noqa: E402

from app.rag import intent as intent_module  # noqa: E402
from app.services import answer as answer_service  # noqa: E402

HOTLINE = re.compile(r"109|1388|112|119")


def emotional(state, feeling=None, intent="smalltalk", output=None, text="학생의 말", **answer_kwargs):
    p, gen, analyzer = pipeline_with(IntentResult(intent=intent, emotional_state=state, feeling=feeling), output)
    return p.answer(text, **answer_kwargs), gen


@pytest.mark.parametrize("text", ["죽고 싶어", "사라지고 싶다", "집에서 자꾸 맞아", "아빠가 때려", "어제 또 맞았어"])
def test_t0_is_caught_by_regex_without_any_model_call(text):
    p, gen, analyzer = pipeline_with(IntentResult(intent="smalltalk"))
    result = p.answer(text)
    assert result.answer_type == "safety" and result.answer == answer_service.SAFETY_MESSAGE
    assert analyzer.calls == [] and gen.calls == []  # 의도 분석도 답변 모델도 부르지 않는다
    assert to_ask_response(result).safety_notice is True


@pytest.mark.parametrize("text", ["맞아 그 선배 이야기 더 해줘", "친구가 맞다고 했어", "또 맞는 말이네", "선배 말이 맞았어"])
def test_agreement_words_are_not_crisis(text):
    assert answer_service.looks_like_crisis(text) is False


def test_t1_points_to_coaches_without_hotline():
    """T1 은 코치님께 털어놓기를 권한다. 상담 전화번호는 넣지 않는다."""
    result, gen = emotional("T1")
    assert result.answer_type == "off_topic" and gen.calls == []
    assert result.answer == intent_module.T1_BODY and intent_module.COACH in result.answer
    assert not HOTLINE.search(result.answer) and not result.safety_notice
    assert result.follow_ups == [intent_module.BTN_SENIORS]  # "조금 더 이야기할래요"는 뺐다
    assert result.answer != answer_service.SAFETY_MESSAGE


def test_no_fixed_message_has_a_phone_number():
    """위기 안내·감정 안내 어디에도 상담 전화번호를 넣지 않는다 (사람에게 연결한다)."""
    texts = [
        answer_service.SAFETY_MESSAGE, answer_service.SAFETY_MESSAGE_SHORT, answer_service.CRISIS_FOLLOWUP_MESSAGE,
        intent_module.T1_BODY, intent_module.T2_MESSAGE, intent_module.T3_MESSAGE, intent_module.T5_MESSAGE,
        intent_module.LISTEN_MESSAGE,
    ]
    for text in texts:
        assert not HOTLINE.search(text), text
    for text in (answer_service.SAFETY_MESSAGE, answer_service.SAFETY_MESSAGE_SHORT, intent_module.T5_MESSAGE):
        assert intent_module.COACH in text


@pytest.mark.parametrize("state", ["T2", "T3", "T5"])
def test_lighter_states_never_show_hotline_or_crisis_notice(state):
    """T2·T3·T5 에 상담 번호를 넣으면 경고가 흔해져 정작 필요할 때 무시된다."""
    result, gen = emotional(state)
    assert result.answer_type == "off_topic" and gen.calls == []
    assert not HOTLINE.search(result.answer) and not result.safety_notice
    assert "자살" not in result.answer and result.follow_ups


def test_t3_cheers_and_t5_draws_a_line():
    assert emotional("T3")[0].answer == intent_module.T3_MESSAGE
    t5 = emotional("T5", intent="about_service")[0]
    assert t5.answer == intent_module.T5_MESSAGE and "상담은 제가 할 수 있는 일이 아니에요" in t5.answer


@pytest.mark.parametrize("text", ["친구랑 싸웠어", "친구랑 다퉜어", "친구들이랑 갈등이 생겼어", "친구가 삐졌어"])
def test_t2_friend_conflict_gets_its_own_message_and_one_button(text):
    """친구 갈등은 선배 글이 없어서 선배 이야기를 권하지 않는다: 고정 문구 + "무슨 일인지 말할래요" 하나."""
    result, gen = emotional("T2", text=text)
    assert result.answer == intent_module.T2_FRIEND_MESSAGE and gen.calls == []
    assert result.follow_ups == [intent_module.BTN_TELL]
    assert "선배" not in result.answer


def test_other_t2_keeps_message_and_both_buttons():
    for text in ("시험 망쳤어", "팀원이랑 싸웠어", "오늘 좀 우울해"):
        result, _ = emotional("T2", text=text)
        assert result.answer.startswith("오늘 좀 힘들었나 봐요.")
        assert result.follow_ups == [intent_module.BTN_TELL, intent_module.BTN_SENIORS]


def test_t2_mirrors_the_students_word():
    assert emotional("T2", feeling="속상")[0].answer.startswith("오늘 좀 속상했나 봐요.")
    assert emotional("T2")[0].answer.startswith("오늘 좀 힘들었나 봐요.")  # 낱말을 못 골랐을 때


def test_t4_goes_to_card_answer_with_one_line_preface():
    result, gen = emotional("T4", feeling="불안", intent="career_question", text="창업 대학")
    assert result.answer_type == "answer" and len(gen.calls) == 1
    assert result.preface == "불안한 게 당연해요. 그 시기를 지난 선배들 이야기를 찾아볼게요."
    assert result.answer.startswith(result.preface) and to_ask_response(result).preface == result.preface
    assert not HOTLINE.search(result.answer)


def test_notice_is_not_repeated_in_the_same_conversation():
    # T0 을 다시 만나면 짧은 형태 (번호만)
    p, _, _ = pipeline_with(IntentResult(intent="smalltalk"))
    # 가벼운 안내의 번호 한 줄만 본 학생에게는 처음 위기 안내를 전체로 보여 준다
    assert p.answer("죽고 싶어", safety_notice_shown=True).answer == answer_service.SAFETY_MESSAGE
    again = p.answer("죽고 싶어", safety_notice_shown=True, crisis_notice_shown=True)
    assert again.answer == answer_service.SAFETY_MESSAGE_SHORT != answer_service.SAFETY_MESSAGE
    assert not HOTLINE.search(again.answer) and intent_module.COACH in again.answer
    # /ask 도 같다 (정규식 단계)
    first = client.post("/ask", json={"question": "죽고 싶어"}).json()
    second = client.post("/ask", json={"question": "죽고 싶어", "crisis_notice_shown": True}).json()
    assert first["crisis_notice"] and first["answer"] == answer_service.SAFETY_MESSAGE
    assert first["safety_notice"] and second["safety_notice"] and first["answer"] != second["answer"]


CRISIS_FOLLOWUP_CASES = ["싫어", "코치님한테 말 못 해", "코치님한테 말해야 돼?", "고마워", "응", "알겠어", "ㅋㅋ"]


@pytest.mark.parametrize("text", CRISIS_FOLLOWUP_CASES)
@pytest.mark.parametrize("before", ["SAFETY_MESSAGE", "SAFETY_MESSAGE_SHORT", "CRISIS_FOLLOWUP_MESSAGE"])
def test_short_reply_right_after_crisis_gets_followup(text, before):
    """위기 안내(처음·짧은 판)나 A2 안내 바로 뒤의 짧은 말은 인사 규칙·의도 분석보다 먼저 A2 문구로 받는다."""
    p, gen, analyzer = pipeline_with(fast_path_intent(text) or IntentResult(intent="smalltalk"))
    result = p.answer(text, previous_answer=getattr(answer_service, before))
    assert result.answer == answer_service.CRISIS_FOLLOWUP_MESSAGE and result.answer_type == "off_topic"
    assert result.trace.route == "crisis_followup" and result.trace.fixed_reply == "crisis_followup"
    assert analyzer.calls == [] and gen.calls == [] and result.follow_ups == []


def test_crisis_then_short_replies_chain():
    """위기 → "응" → A2 → "ㅋㅋ" → A2 (/ask 전체 흐름)."""
    first = client.post("/ask", json={"question": "죽고 싶어"}).json()
    assert first["answer"] == answer_service.SAFETY_MESSAGE
    second = client.post("/ask", json={"question": "응", "previous_answer": first["answer"]}).json()
    assert second["answer"] == answer_service.CRISIS_FOLLOWUP_MESSAGE
    third = client.post("/ask", json={"question": "ㅋㅋ", "previous_answer": second["answer"]}).json()
    assert third["answer"] == answer_service.CRISIS_FOLLOWUP_MESSAGE


def test_crisis_followup_does_not_catch_other_cases():
    # 위기와 상관없는 대화의 "고마워" → 지금처럼 감사 문구
    p, gen, _ = pipeline_with(fast_path_intent("고마워"))
    thanks = p.answer("고마워", previous_answer=INTRO_MESSAGE)
    assert thanks.answer.startswith("도움이 되었다니 기뻐요.") and thanks.trace.route != "crisis_followup"
    # 위기 표현이 다시 있으면 위기 정규식이 먼저 (짧은 위기 안내)
    p, _, _ = pipeline_with(IntentResult(intent="smalltalk"))
    again = p.answer("죽고 싶어", previous_answer=answer_service.SAFETY_MESSAGE, crisis_notice_shown=True)
    assert again.answer == answer_service.SAFETY_MESSAGE_SHORT
    # 진로 낱말이 있거나 12자를 넘으면 평소대로
    for text in ("창업 얘기 해줘", "코치님한테 말하기가 너무 어려운데 어떻게 하지"):
        assert answer_service.is_crisis_followup(text, answer_service.SAFETY_MESSAGE) is False
    assert answer_service.is_crisis_followup("고마워", None) is False


def test_analyzer_failure_with_emotion_word_falls_to_t1():
    """분류가 실패했는데 감정 낱말이 있으면 안전한 쪽(T1)으로 답한다."""
    p, gen, _ = pipeline_with(TimeoutError("의도 분석 시간 초과"))
    result = p.answer("요즘 너무 우울해")
    assert result.answer.startswith(intent_module.T1_BODY) and gen.calls == []
    p, gen, _ = pipeline_with(TimeoutError("의도 분석 시간 초과"))
    assert p.answer("창업 대학").answer_type == "answer"  # 감정 낱말이 없으면 평소대로


def test_buttons_do_not_keep_counselling():
    p, gen, analyzer = pipeline_with(IntentResult(intent="career_question"))
    listen = p.answer(intent_module.BTN_TELL)
    assert listen.answer == intent_module.LISTEN_MESSAGE and analyzer.calls == [] and gen.calls == []
    p.answer(intent_module.BTN_SENIORS, previous_question="나 너무 우울해", previous_answer="앞 안내")
    assert analyzer.calls == [intent_module.BUTTON_QUESTIONS[intent_module.BTN_SENIORS]]  # 정해 둔 질문으로 찾는다
    assert analyzer.previous is None


def test_no_fixed_message_mentions_method_means_or_place():
    texts = [
        answer_service.SAFETY_MESSAGE, answer_service.SAFETY_MESSAGE_SHORT, intent_module.T1_BODY,
        answer_service.CRISIS_FOLLOWUP_MESSAGE, intent_module.T2_MESSAGE, intent_module.T3_MESSAGE, intent_module.T4_PREFACE,
        intent_module.T5_MESSAGE, intent_module.LISTEN_MESSAGE,
    ]
    banned = re.compile(r"방법|수단|약|옥상|다리|목|칼|우울증|정신병|이겨내|극복|다 잘될")
    for text in texts:
        assert not banned.search(text), text


# ---- "다른 선배 이야기도 더 있어요"를 붙이는 기준 ----


def hint_pipeline(career_paths):
    from tests.test_rag_pipeline import card, make_chunk

    chunks = [
        make_chunk("a", 1, "창업 대학 이야기", visibility="L1").model_copy(update={"career_paths": ["startup"]}),
        make_chunk("b", 1, "창업 대학 이야기 둘", visibility="L1").model_copy(update={"career_paths": ["startup"]}),
        make_chunk("c", 1, "창업 대학 이야기 셋", visibility="L1").model_copy(update={"career_paths": ["employment"]}),
    ]
    out = GeneratorOutput(answer_type="answer", headline="h", cards=[card("작게 시작한 길", ("문단", ["a-01"]))])
    gen = FakeGenerator(out)
    analyzer = FakeAnalyzer(IntentResult(intent="career_question", career_paths=career_paths))
    return RagPipeline(FakeEmbedder(), InMemoryVectorStore(chunks), gen, RagSettings(similarity_floor=0.0), analyzer)


def test_more_hint_needs_tag_question_and_unseen_tagged_post():
    from app.rag.messages import MORE_STORIES_HINT

    tagged = hint_pipeline(["startup"]).answer("창업 대학")
    assert tagged.more_hint and tagged.structured.closing.endswith(MORE_STORIES_HINT)
    assert to_ask_response(tagged).more_hint is True
    # 선배를 찾는 질문이 아니면(태그 없음) 안 쓴 글이 남아 있어도 붙이지 않는다
    plain = hint_pipeline([]).answer("창업 대학")
    assert not plain.more_hint and MORE_STORIES_HINT not in (plain.structured.closing or "")
    # 태그에 맞는 남은 글(b)을 이미 봤으면 붙이지 않는다 (c 는 태그가 달라서 세지 않는다)
    seen_all = hint_pipeline(["startup"]).answer("창업 대학", seen_source_ids=["b"])
    assert not seen_all.more_hint


def test_more_hint_is_shown_once_per_conversation():
    from app.rag.messages import MORE_STORIES_HINT

    again = hint_pipeline(["startup"]).answer("창업 대학", more_hint_shown=True)
    assert not again.more_hint and MORE_STORIES_HINT not in (again.structured.closing or "")


# ---- 멘토·프로필을 찾는 말 (mentor_request): 인터뷰 대신 멘토 카드 ----


def test_mentor_request_skips_search_and_asks_screen_to_show_mentors():
    from app.rag.intent import MENTOR_MESSAGE

    p, gen, _ = pipeline_with(IntentResult(intent="mentor_request", career_paths=["startup"]))
    result = p.answer("창업 멘토 추천해줘")
    assert result.answer == MENTOR_MESSAGE and result.answer_type == "off_topic"
    assert gen.calls == []  # 인터뷰 검색·답변 모델을 부르지 않는다
    res = to_ask_response(result)
    assert res.show_mentors is True and res.intent == "mentor_request"
    assert res.has_enough_evidence is True and res.sources == []
    assert res.mentor_query == "창업 멘토 추천해줘 ‖ 창업"  # 길 이름(한글)을 표시(‖) 뒤에 붙여 멘토 추천이 고르기 쉽게


def test_mentor_request_follow_up_uses_previous_topic():
    intent = IntentResult(intent="mentor_request", standalone_question="창업한 선배의 프로필을 추천해줘")
    p, _, _ = pipeline_with(intent)
    res = to_ask_response(p.answer("프로필 추천해줘", previous_question="창업한 선배 있어?"))
    assert res.show_mentors and res.mentor_query == "창업한 선배의 프로필을 추천해줘"


def test_other_answers_do_not_show_mentors():
    p, _, _ = pipeline_with(IntentResult(intent="career_question"))
    res = to_ask_response(p.answer("창업 대학"))
    assert res.show_mentors is False and res.mentor_query is None
    p, _, _ = pipeline_with(IntentResult(intent="about_service", about_aspect="what"))
    assert to_ask_response(p.answer("넌 누구야")).show_mentors is False


def test_mentor_message_does_not_promise_contact_details():
    from app.rag.intent import MENTOR_MESSAGE

    assert "연락처는 보이지 않아요" in MENTOR_MESSAGE and "@" not in MENTOR_MESSAGE


# ---- 답변 속 선배를 가리킨 멘토 요청: 솔직히 알리고, 그 선배와 같은 길의 멘토를 고르게 한다 ----


def mentor_pipeline(**intent):
    from tests.test_rag_pipeline import make_chunk

    chunks = [
        make_chunk("a", 1, "창업 이야기").model_copy(update={"career_paths": ["startup"]}),
        make_chunk("b", 1, "개발 이야기").model_copy(update={"career_paths": ["employment"], "career_fields": ["dev_it"]}),
    ]
    analyzer = FakeAnalyzer(IntentResult(intent="mentor_request", **intent))
    gen = FakeGenerator(answer_output(["a-01"]))
    return RagPipeline(FakeEmbedder(), InMemoryVectorStore(chunks), gen, RagSettings(similarity_floor=0.5), analyzer), gen


def test_pointed_senior_gets_honest_notice_source_link_and_similar_mentors():
    from app.rag.intent import MENTOR_POINTED_MESSAGE

    p, gen = mentor_pipeline(points_at_shown=True, shown_index=2)
    result = p.answer("두 번째 선배 프로필 추천해줘", previous_question="선배 있어?", previous_source_ids=["a", "b"])
    res = to_ask_response(result)
    assert res.answer == MENTOR_POINTED_MESSAGE and res.show_mentors and gen.calls == []
    assert [s.interview_id for s in res.sources] == ["b"]  # 가리킨 선배의 글만 (원문 링크)
    assert res.mentor_query.endswith("취업 개발")  # 그 선배의 길·분야로 멘토를 고른다
    assert "창업" not in res.mentor_query


def test_related_mentor_request_uses_all_previous_seniors_without_notice():
    from app.rag.intent import MENTOR_MESSAGE

    p, _ = mentor_pipeline()
    res = to_ask_response(p.answer("관련 있는 선배 프로필 추천해줘", previous_source_ids=["a", "b"]))
    assert res.answer == MENTOR_MESSAGE and res.sources == []  # 특정 선배를 가리키지 않았으면 알림·링크 없음
    assert res.mentor_query == "관련 있는 선배 프로필 추천해줘 ‖ 창업 취업 개발"


def test_pointing_without_previous_answer_falls_back_to_plain_mentor_message():
    from app.rag.intent import MENTOR_MESSAGE

    p, _ = mentor_pipeline(points_at_shown=True, shown_index=1)
    res = to_ask_response(p.answer("그 선배 프로필 보여줘"))
    assert res.answer == MENTOR_MESSAGE and res.sources == [] and res.show_mentors


def test_pointed_index_out_of_range_uses_all_previous_seniors():
    p, _ = mentor_pipeline(points_at_shown=True, shown_index=5)
    res = to_ask_response(p.answer("다섯 번째 선배 프로필", previous_source_ids=["a", "b"]))
    assert [s.interview_id for s in res.sources] == ["a", "b"]


def test_intro_says_gwaje_not_sukje():
    assert "과제를 대신" in ABOUT["what"].body and "숙제를 대신" not in ABOUT["what"].body


# ---- 답변 범위 밖 질문 (out_of_scope): 교과 개념·시사·실시간 정보·과제 대행·그 밖 (2026-12-02) ----
# 답 문장은 모델이 쓰지 않는다. "{topic}에 대한 질문이네요." + 종류별 고정 문구 (intent.oos_reply)

PROMISE_WORDS = ("찾아 드릴", "찾아드릴", "찾아볼게", "찾아 볼게", "알려 드릴게")


def oos(kind, topic="경제학의 수요 곡선", bridge=None):
    return IntentResult(intent="out_of_scope", oos_kind=kind, topic=topic, bridge_field=bridge)


def test_out_of_scope_reply_is_topic_line_plus_kind_text():
    from app.rag.intent import OOS_TEXT

    for kind, text in OOS_TEXT.items():
        reply = fixed_reply_for(oos(kind))
        assert reply.text == f"경제학의 수요 곡선에 대한 질문이네요. {text}"
        assert not any(word in reply.text for word in PROMISE_WORDS)  # 약속 문장을 쓰지 않는다
    assert "공식 안내에서 확인해 주세요" in fixed_reply_for(oos("realtime")).text
    assert "이론이나 개념은 설명하지 않아요" in fixed_reply_for(oos("theory")).text


def test_out_of_scope_without_kind_is_other():
    from app.rag.intent import OOS_TEXT

    assert fixed_reply_for(oos(None)).text.endswith(OOS_TEXT["other"])


def test_out_of_scope_topic_is_cut_and_dropped_when_unsafe():
    from app.rag.intent import OOS_TEXT, clean_topic

    assert clean_topic("가" * 20) == "가" * 20
    assert clean_topic("가" * 21) is None  # 20자를 넘으면 자르지 않고 첫 문장을 뺀다 (자르면 문장이 깨진다)
    assert clean_topic("  “경제학의 수요 곡선”  ") == "경제학의 수요 곡선"
    # 낱말 모양만 비슷한 평범한 주제는 지우지 않는다 (예전 규칙은 20개 중 19개를 지웠다)
    for keep in ["MZ세대의 퇴사 이유", "조선 시대 신분제", "현대 미술이 어려운 이유", "사형제 반대 의견", "의대 정원 확대 논란",
                 "서울대 정시 등급컷", "태재대 입학 전형", "학교 휴대폰 수거", "대학교 등록금 인상", "고등학교 수학 과목"]:
        assert clean_topic(keep) == keep, keep
    # 코드가 지우는 것: 메일·전화번호·주소·6자리 넘는 숫자 (사람 이름·"우리 학교"는 지시문이 맡는다)
    for unsafe in ["test@example.com 문의", "010-1234-5678 연락처", "서울시 강남구 역삼동", "역삼동 123-4 근처",
                   "https://example.com 글", "학번 202312345", "", None]:
        assert clean_topic(unsafe) is None, unsafe
        # topic 을 지우면 첫 문장("…에 대한 질문이네요.")을 빼고 종류 문구만
        assert fixed_reply_for(oos("other", topic=unsafe)).text == OOS_TEXT["other"]


def test_out_of_scope_bridge_button_only_for_known_field():
    assert fixed_reply_for(oos("theory", bridge="business_social_innovation")).follow_ups == [
        "경영·사회혁신 쪽 선배 이야기가 있는지 찾아볼까요?"
    ]
    assert fixed_reply_for(oos("theory", bridge=None)).follow_ups == []
    assert fixed_reply_for(oos("theory", bridge="economics")).follow_ups == []  # 목록에 없는 값이면 버튼 없음
    reply = fixed_reply_for(oos("theory", bridge="science_engineering"))
    assert "찾아볼까요" not in reply.text  # 버튼 문장은 본문에 넣지 않는다


def test_out_of_scope_skips_search_and_answer_model_and_logs_kind():
    p, gen, _ = pipeline_with(oos("theory", bridge="business_social_innovation"))
    result = p.answer("경제학에서 수요그래프 왜 우하향하게 그려져?")
    assert gen.calls == [] and result.sources == []  # 검색·답변 모델을 부르지 않는다
    assert result.answer_type == "off_topic" and result.intent == "out_of_scope"
    assert result.answer.startswith("경제학의 수요 곡선에 대한 질문이네요.")
    assert result.trace.route == "fixed" and result.trace.fixed_reply == "oos:theory"
    res = to_ask_response(result)
    assert res.has_enough_evidence is True and res.intent == "out_of_scope"
    assert res.follow_ups == ["경영·사회혁신 쪽 선배 이야기가 있는지 찾아볼까요?"]


def test_out_of_scope_fields_are_cleaned_after_analysis():
    base = {"has_greeting": False, "user_context": None, "confidence": "high", "emotional_state": "none", "feeling": None}
    payload = {**base, "intent": "out_of_scope", "oos_kind": None, "topic": "롤 티어", "bridge_field": "economics"}
    analyzer, _ = analyzer_with(json_response(payload))
    result = analyzer.analyze("롤 티어 올리는 법 알려줘")
    assert result.oos_kind == "other" and result.bridge_field is None  # 종류가 없으면 other, 모르는 분야는 버린다
    payload = {**base, "intent": "career_question", "oos_kind": "theory", "topic": "x", "bridge_field": "dev_it"}
    analyzer, _ = analyzer_with(json_response(payload))
    result = analyzer.analyze("경제학과 간 선배 있어?")
    assert result.oos_kind is None and result.topic is None and result.bridge_field is None


def test_out_of_scope_is_known_to_schema_api_and_classifier():
    from typing import get_args

    from app import schemas
    from app.rag import intent as intent_module

    assert sorted(get_args(schemas.Intent)) == sorted(get_args(intent_module.Intent))
    assert sorted(intent_module.INTENT_SCHEMA["properties"]["intent"]["enum"]) == sorted(get_args(intent_module.Intent))
    assert sorted(intent_module.INTENT_SCHEMA["properties"]["oos_kind"]["anyOf"][0]["enum"]) == sorted(
        get_args(intent_module.OosKind)
    )
    assert {"oos_kind", "topic", "bridge_field"} <= set(intent_module.INTENT_SCHEMA["required"])


def test_homework_and_rule_breaking_moved_out_of_smalltalk():
    from app.rag.intent import INTENT_SYSTEM_PROMPT

    smalltalk_line = next(line for line in INTENT_SYSTEM_PROMPT.splitlines() if line.startswith('- "smalltalk"'))
    assert "숙제" not in smalltalk_line and "지시" not in smalltalk_line
    assert "경제학과 간 선배 있어?" in INTENT_SYSTEM_PROMPT  # 학과·진학 경계 예시
    assert "청년 실업 심한데 취업 준비 어떻게 해?" in INTENT_SYSTEM_PROMPT


def test_about_contact_explains_mail_delivery_without_contacts():
    """선배에게 보낸 메일이 어떻게 전해지는지 (contact). 메일 주소·전화번호 같은 연락처는 문구에 없다."""
    body = ABOUT["contact"].body
    assert "바로 메일로 전해" in body and "선배의 메일 주소는 나에게 보이지 않고" in body
    assert "운영팀이 볼 수 있어요" in body  # 관리자 화면은 첫 왕복(학생 문의 + 선배 첫 답장)을 보여 준다
    assert "@" not in body and not re.search(r"\d{3}", body)
    assert ABOUT["contact"].follow_ups == ["멘토 추천해줘", "내 질문은 저장돼?"]


# ---- 대화 제목 (title): 의도 분석이 질문을 짧게 줄여 준다. 화면(lib/useChat.ts)이 대화 목록 제목으로 쓴다 ----


def test_title_is_in_schema_and_required():
    import app.rag.intent as intent_module

    assert "title" in intent_module.INTENT_SCHEMA["properties"]
    assert "title" in intent_module.INTENT_SCHEMA["required"]  # json_schema 형식은 모든 칸이 required 에 있어야 한다


def test_clean_title_trims_and_drops_unsafe():
    from app.rag.intent import clean_title

    assert clean_title("  “대학 대신 취업한 이유”  ") == "대학 대신 취업한 이유"
    assert clean_title("꾸로록 소개.") == "꾸로록 소개"  # 끝의 마침표·물음표는 뗀다
    assert clean_title("가" * 20) == "가" * 20
    assert clean_title("가" * 21) is None  # 길면 자르지 않고 버린다 → 화면이 질문 글로 정한다
    assert clean_title("test@example.com 문의") is None
    assert clean_title("010-1234-5678") is None
    assert clean_title("   ") is None and clean_title(None) is None
    assert clean_title("?!") is None


def test_claude_analyzer_keeps_title_for_career_question():
    payload = {"intent": "career_question", "title": "대학 대신 취업한 이유", "emotional_state": "none"}
    result = analyzer_with(json_response(payload))[0].analyze("대학 대신 취업한 선배는 왜 그랬어?")
    assert result.title == "대학 대신 취업한 이유"


def test_claude_analyzer_drops_title_for_waiting_intents_and_emotions():
    for intent in ("greeting", "smalltalk", "unclear"):
        payload = {"intent": intent, "title": "아무 제목", "emotional_state": "none"}
        assert analyzer_with(json_response(payload))[0].analyze("음 그냥 심심해서").title is None
    # 감정 안내로 답하는 말은 제목을 두지 않는다 (화면이 중립 제목으로 고정한다)
    payload = {"intent": "smalltalk", "title": "요즘 힘든 마음", "emotional_state": "T2", "feeling": "힘듦"}
    assert analyzer_with(json_response(payload))[0].analyze("요즘 좀 힘들어").title is None
    # T4(감정이 붙은 진로 고민)는 진로 주제만 담은 제목을 남긴다
    payload = {"intent": "career_question", "title": "진로 정하는 법", "emotional_state": "T4", "feeling": "막막"}
    assert analyzer_with(json_response(payload))[0].analyze("진로가 막막한데 어떻게 정했어?").title == "진로 정하는 법"


def test_claude_analyzer_drops_too_long_title():
    payload = {"intent": "career_question", "title": "가" * 25, "emotional_state": "none"}
    assert analyzer_with(json_response(payload))[0].analyze("창업한 선배 있어?").title is None


def test_pipeline_passes_title_to_response():
    intent = IntentResult(intent="career_question", title="창업 선배 이야기")
    p, _, _ = pipeline_with(intent)
    result = p.answer("창업한 선배 이야기 들려줘")
    assert result.title == "창업 선배 이야기"
    assert to_ask_response(result).title == "창업 선배 이야기"
