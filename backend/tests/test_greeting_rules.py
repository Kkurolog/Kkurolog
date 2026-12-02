"""인사말 규칙 (app/rag/greeting.py + intent_rules.json). AI 호출 없음. 계획: docs/proposals/greeting-plan.md"""

import json
import re
from pathlib import Path

import pytest

from app.rag import greeting
from app.rag.greeting import match_greeting, normalize, restore_english_typing
from app.rag.intent import INTRO_MESSAGE, IntentResult, fast_path_intent, fixed_reply_for

CASES = json.loads((Path(__file__).resolve().parents[2] / "scripts/eval/greeting_cases.json").read_text(encoding="utf-8"))[
    "cases"
]


def test_rules_file_is_valid():
    for kind, pattern in greeting.RULES["kinds"].items():
        re.compile(pattern)
    assert set(greeting.REPLIES) == {"howareyou", "bye", "thanks", "laugh"}  # hello 는 INTRO_MESSAGE
    assert all(text.strip() for text in greeting.REPLIES.values())
    assert greeting.MAX_CHARS == 12


@pytest.mark.parametrize("case", CASES, ids=[c["text"] for c in CASES])
def test_greeting_cases(case):
    """인사 40개는 기대한 kind 로, 인사가 아닌 48개는 하나도 잡지 않는다 (오포착 0)."""
    match = match_greeting(case["text"])
    assert (match.kind if match else None) == case["expect"]


def test_normalize():
    assert normalize("안녕!!") == "안녕"
    assert normalize("안녕?") == "안녕?"
    assert normalize("안녕하세요오오오") == "안녕하세요오오"  # 같은 글자 3번 넘게 → 2번
    assert normalize("ㅎㅇㅎㅇㅎㅇ") == "ㅎㅇ"  # 덩어리 반복 → 하나
    assert normalize("하하하") == "하하"
    assert normalize("안녕? 창업?") == "안녕? 창업?"  # 가운데 물음표는 남는다 → 전체 일치에서 걸린다


def test_english_typing_restore():
    assert restore_english_typing("dkssud") == "안녕"
    assert restore_english_typing("dkssudgktpdy") == "안녕하세요"
    assert restore_english_typing("wlsfh rhals") == "진로 고민"
    assert restore_english_typing("안녕") is None  # 영문 자판 글자만으로 된 글이 아니면 바꾸지 않는다


def test_english_words_are_not_restored():
    """hi·ok·thx·lol 같은 영어 원문은 영타로 바꾸지 않는다 (ok·okay 는 짧은 대답이라 규칙이 잡지 않는다)."""
    assert match_greeting("hi").restored is False
    assert match_greeting("lol").kind == "laugh"
    assert match_greeting("ok") is None and match_greeting("okay") is None
    assert match_greeting("dkssud").restored is True and match_greeting("dkssud").stage == "rule:hello(영타)"


def test_fast_path_result_and_replies():
    """규칙이 정한 kind 는 intent=greeting 그대로, 문구만 kind 별로. 판정 주체는 decided_by (질문 기록 intent_model)."""
    bye = fast_path_intent("잘 가")
    assert bye.intent == "greeting" and bye.greeting_kind == "bye" and bye.decided_by == "rule:bye"
    assert fixed_reply_for(bye).text == "좋은 하루 보내요. 꾸로록은 여기 있을 테니 언제든 놀러 오세요!"
    assert fixed_reply_for(bye).follow_ups == []  # bye·thanks·laugh 는 버튼 없이 문구만
    assert fixed_reply_for(fast_path_intent("고마워")).text.startswith("도움이 되었다니 기뻐요.")
    assert fixed_reply_for(fast_path_intent("ㅋㅋㅋ")).text.startswith("꾸로록도 기분이 좋아지네요.")
    howareyou = fixed_reply_for(fast_path_intent("잘 지내?"))
    assert howareyou.text.startswith("요즘 어떤 고민이 있어요?")
    assert howareyou.follow_ups == ["진로를 고민했던 선배 이야기 들려줘", "엑시트하고 바로 취업한 선배는 왜 대학 대신 회사를 골랐어요?"]
    for text in ("고마워", "ㅋㅋㅋ"):  # 감사·웃음은 버튼 없음
        assert fixed_reply_for(fast_path_intent(text)).follow_ups == []
    assert fixed_reply_for(fast_path_intent("안녕")).text == INTRO_MESSAGE
    # 분석 모델이 greeting 으로 판정한 경우(kind 없음)는 지금처럼 꾸로록 소개
    assert fixed_reply_for(IntentResult(intent="greeting")).text == INTRO_MESSAGE
    assert "decided_by" not in IntentResult(intent="greeting", decided_by="rule:hello").model_dump()


def test_pipeline_records_rule_stage():
    """규칙이 정하면 trace.intent_stage 에 "rule:kind" (질문 기록 intent_model 칸), 고정 문구 종류는 greeting 그대로."""
    from app.asklog.recorder import build_row
    from app.rag.adapter import to_ask_response
    from tests.test_intent import pipeline_with

    p, gen, _ = pipeline_with(fast_path_intent("고마워"))
    result = p.answer("고마워")
    assert gen.calls == [] and result.trace.intent_stage == "rule:thanks" and result.trace.fixed_reply == "greeting"
    row = build_row("id", "고마워", to_ask_response(result), result.trace, 0)
    assert row["intent_model"] == "rule:thanks" and row["fixed_reply"] == "greeting" and row["intent"] == "greeting"
