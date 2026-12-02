"""
받아쓰기 대본 정리 규칙 테스트 (app/ingest/transcript.py). AI·DB 를 부르지 않는다.
여기 나오는 대본은 모두 지어낸 글이다 (실제 인터뷰 원문을 테스트에 넣지 않는다).
"""

from app.ingest import text as textlib
from app.ingest import transcript as t

GLOSSARY = {"거캠": ["버캠", "코킴"], "MTA": ["MDA"]}

SPEAKER_TIME = """하루 / 00:01
안녕하세요 시작할게요.
엑시트하고 나서 뭘 하셨어요?

감자 / 00:10
바로 회사에 들어갔어요.

하루 / 00:15
네

감자 / 00:16
처음엔 버캠이랑 너무 달라서 힘들었어요.

하루 / 00:30
아하 그렇군요. MDA 는 어땠어요?
"""

PARTICIPANT_TIME = """참석자 1 00:06
질문 하나 드릴게요.

참석자 2 00:13
네 좋아요.

참석자 1 01:02:03
음...

참석자 2 01:02:05
그때 고민이 많았어요.
"""

TIME_ONLY = """00:01
왜 그 길을 골랐어요?

00:05
네.

00:06
재밌어 보여서요.
"""


def test_detect_format():
    assert t.detect_format(textlib.lines_of(SPEAKER_TIME)) == "speaker_time"
    assert t.detect_format(textlib.lines_of(PARTICIPANT_TIME)) == "participant_time"
    assert t.detect_format(textlib.lines_of(TIME_ONLY)) == "time_only"
    assert t.detect_format(["Q: 질문", "차슈: 답", "", "문단만 있는 글"]) == "plain"
    # 시간처럼 생긴 줄이 한두 개뿐이면 대본으로 보지 않는다
    assert t.detect_format(["12:30", "점심을 먹었다.", "감자 / 00:10", "한 줄"]) == "plain"


def test_speaker_time_becomes_labeled_turns():
    out = t.standardize(SPEAKER_TIME, GLOSSARY)
    assert out.text == (
        "하루: 안녕하세요 시작할게요.\n엑시트하고 나서 뭘 하셨어요?\n\n"
        "감자: 바로 회사에 들어갔어요.\n처음엔 거캠이랑 너무 달라서 힘들었어요.\n\n"  # 맞장구가 빠져 답이 이어진다
        "하루: 아하 그렇군요. MTA 는 어땠어요?"
    )
    r = out.report
    assert (r.format, r.turns, r.dropped_backchannels, r.corrections_total) == ("speaker_time", 3, 1, 2)
    assert [(c.line, c.before, c.after) for c in r.corrections] == [(5, "버캠", "거캠"), (7, "MDA", "MTA")]
    assert out.text.split("\n")[4].startswith("처음엔 거캠")  # 기록의 줄 번호 = 바꾼 뒤 글의 줄 번호


def test_participant_and_time_only():
    out = t.standardize(PARTICIPANT_TIME, {})
    assert out.text == "참석자 1: 질문 하나 드릴게요.\n\n참석자 2: 네 좋아요.\n그때 고민이 많았어요."
    assert out.report.dropped_backchannels == 1

    out = t.standardize(TIME_ONLY, {})
    # 말한 사람 표시가 없으면 말만 남긴다. 누가 한 맞장구인지 알 수 없어서 "네."도 남긴다
    assert out.text == "왜 그 길을 골랐어요?\n\n네.\n\n재밌어 보여서요."
    assert (out.report.format, out.report.turns, out.report.dropped_backchannels) == ("time_only", 3, 0)


def test_yes_answer_to_a_question_is_kept():
    """질문 바로 뒤의 "네."는 대답이다. 빼면 진행자의 두 질문이 한 차례로 붙어 버린다."""
    raw = "하루 / 00:01\n엑시트하고 바로 취업했어요?\n감자 / 00:03\n네.\n하루 / 00:05\n그럼 대학은요?\n감자 / 00:07\n2년 뒤에 갔어요."
    out = t.standardize(raw, {})
    assert out.text == "하루: 엑시트하고 바로 취업했어요?\n\n감자: 네.\n\n하루: 그럼 대학은요?\n\n감자: 2년 뒤에 갔어요."
    assert out.report.dropped_backchannels == 0


def test_backchannel_at_the_edges_is_kept():
    """앞이나 뒤에 이어 말할 사람이 없으면 끼어든 맞장구가 아니다."""
    raw = "하루 / 00:01\n네\n감자 / 00:03\n안녕하세요 반가워요.\n하루 / 00:05\n시작할게요.\n감자 / 00:07\n네"
    out = t.standardize(raw, {})
    assert out.text.startswith("하루: 네\n\n") and out.text.endswith("감자: 네")
    assert out.report.dropped_backchannels == 0


def test_article_with_a_few_time_lines_is_plain():
    """기사 안에 시간표 몇 줄이 있어도 대본으로 보지 않는다 (시간 줄이 지워지지 않게)."""
    article = ["행사는 이렇게 진행됐다.", "10:00", "개회", "11:30", "발표", "13:00", "점심"] + [f"본문 문단 {i}" for i in range(20)]
    assert t.detect_format(article) == "plain"
    assert t.standardize("\n".join(article), {}).text == "\n".join(article)


def test_labels_are_stripped_when_cutting_chunks():
    """바꾼 글에서 조각을 자를 때 '이름:' 말머리가 떨어진다 (text.take_lines 와 맞물리는지)."""
    lines = textlib.lines_of(t.standardize(SPEAKER_TIME, GLOSSARY).text)
    assert textlib.take_lines(lines, 4, 5, ["하루", "감자"]) == "바로 회사에 들어갔어요.\n처음엔 거캠이랑 너무 달라서 힘들었어요."


def test_plain_text_is_untouched_except_footer_and_glossary():
    raw = "제목\n\nQ: 버캠은 어땠나요?\n차슈: 좋았어요.\n\nclovanote.naver.com\n"
    out = t.standardize(raw, GLOSSARY)
    assert out.text == "제목\n\nQ: 거캠은 어땠나요?\n차슈: 좋았어요."
    assert (out.report.format, out.report.removed_footer_lines, out.report.dropped_backchannels) == ("plain", 1, 0)
    assert t.standardize("네\n\n네네\n", {}).text == "네\n\n네네"  # 일반 글에서는 맞장구를 빼지 않는다


def test_backchannel_rule():
    assert t.is_backchannel(["네."]) and t.is_backchannel(["네 네, 음..."]) and t.is_backchannel(["아하!"])
    assert not t.is_backchannel(["네 맞습니다."])  # 내용이 있는 대답은 남긴다
    assert not t.is_backchannel(["아니요"])
    assert not t.is_backchannel(["네 네 네 네 네 네 네 네 네 네"])  # 너무 길면 건드리지 않는다


def test_header_is_read_and_kept():
    raw = "---\n인터뷰 날짜: 2026-11-20\n별명: 감자\n공개등급: L2  # 동의서 기준\n모르는칸: x\n---\n" + SPEAKER_TIME
    out = t.standardize(raw, GLOSSARY)
    assert out.report.header == {"date": "2026-11-20", "nickname": "감자", "visibility": "L2"}
    lines = out.text.split("\n")
    assert lines[0] == "---" and lines[5] == "---" and lines[6] == "" and lines[7].startswith("하루: ")
    assert out.report.corrections[0].line == 12 and lines[11].startswith("처음엔 거캠")  # 머리말 줄만큼 밀린 줄 번호
    # 머리말이 아닌 '---' 는 그대로 둔다
    assert t.standardize("---\n그냥 글\n---\n본문", {}).report.header == {}
    assert t.standardize("---\n그냥 글\n---\n본문", {}).text == "---\n그냥 글\n---\n본문"


def test_shipped_glossary_loads():
    glossary = t.load_glossary()
    assert "버캠" in glossary["거캠"] and all(not key.startswith("_") for key in glossary)
    assert "게임" not in [w for wrongs in glossary.values() for w in wrongs]  # 다른 뜻으로도 쓰이는 말은 넣지 않는다


def test_describe_has_no_source_text():
    line = t.describe(t.standardize(SPEAKER_TIME, GLOSSARY).report)
    assert "맞장구 1개" in line and "교정 2곳" in line and "버캠" not in line
