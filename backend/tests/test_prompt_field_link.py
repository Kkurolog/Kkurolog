"""답변 지시문: 학생이 특정 분야의 선배를 찾으면 카드가 그 분야와의 연결을 드러내야 한다 (지시문 3번)."""

from app.rag.generator import SYSTEM_PROMPT


def test_prompt_asks_cards_to_show_the_link_to_the_asked_field():
    assert "그 분야·길과 어떻게 이어지는지를 body 첫 문단에 드러낸다" in SYSTEM_PROMPT
    # 같은 낱말을 줄이라는 규칙(14번)보다 먼저다: 카드마다 한 번은 남긴다
    assert "카드마다 한 번은 남긴다" in SYSTEM_PROMPT
    # 지어내지 않는다는 원칙은 그대로다
    assert "글에 그 연결이 없으면 지어내지 않는다" in SYSTEM_PROMPT
