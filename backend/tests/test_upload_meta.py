"""올리기 화면 입력 칸 → 머리말 (app/ingest/upload_meta.py). AI·DB 를 부르지 않는다. 대본은 모두 지어낸 글이다."""

from app.ingest import text as textlib
from app.ingest import upload_meta as um
from app.ingest.scan import Finding, apply, wants_masking
from app.ingest.transcript import split_header, standardize


def meta(**values) -> um.UploadMeta:
    return um.UploadMeta(**{"date": "2026-11-20", "visibility": "L2", "mask_request": "no", **values})


BODY = "하루: 왜 그 길을 골랐어요?\n\n감자: 재밌어 보여서요."


def test_header_from_meta_is_read_back_by_split_header():
    text = um.apply(BODY, meta(nickname="감자", mask_request="yes", mask_note="학교 이름", memo="2차 인터뷰"))
    header_lines, values, rest = split_header(textlib.lines_of(text))
    assert header_lines[0] == "---" and header_lines[-1] == "---"
    assert values == {"date": "2026-11-20", "nickname": "감자", "visibility": "L2", "mask_request": "있음 - 학교 이름", "memo": "2차 인터뷰"}
    assert "\n".join(rest).strip() == BODY
    assert wants_masking(values)


def test_unknown_values():
    text = um.apply(BODY, meta(date=None, date_unknown=True, mask_request="unknown"))
    _, values, _ = split_header(textlib.lines_of(text))
    assert values["date"] == "모름" and values["mask_request"] == "모름" and "nickname" not in values
    assert not wants_masking(values)  # '모름'은 안전장치를 켜지 않는다
    assert not wants_masking({"mask_request": "없음"}) and wants_masking({"mask_request": "있음"})


def test_txt_header_is_replaced_but_speakers_are_kept():
    raw = "---\n인터뷰날짜: 2025.01.01\n화자: 참석자 1=진행자, 참석자 2=졸업생\n공개등급: L3\n가려달라는요청: 없음\n---\n" + BODY
    text = um.apply(raw, meta(visibility="L1", mask_request="unknown"))
    _, values, rest = split_header(textlib.lines_of(text))
    assert values["date"] == "2026-11-20" and values["visibility"] == "L1" and values["mask_request"] == "모름"
    assert values["speakers"] == "참석자 1=진행자, 참석자 2=졸업생"  # 화면에 없는 칸은 txt 값을 옮긴다
    assert text.count("---") == 2 and "2025.01.01" not in text


def test_txt_header_with_typos_is_dropped_too():
    """칸 이름 오타로 하나도 못 읽은 머리말도, 모두 '이름: 값' 모양이면 떼고 입력 칸 값을 쓴다."""
    raw = "---\n인터뷰 날자: 2025-01-01\n공개 등굽: L3\n---\n" + BODY
    text = um.apply(raw, meta())
    assert "날자" not in text and text.count("---") == 2 and text.endswith(BODY)


def test_leading_divider_that_is_not_a_header_is_kept():
    raw = "---\n이건 머리말이 아니라 글의 첫 문단이에요\n---\n" + BODY
    assert "첫 문단" in um.apply(raw, meta())


def test_problems():
    assert um.problem(meta()) is None
    assert "날짜" in um.problem(meta(date=None))
    assert "함께" in um.problem(meta(date_unknown=True))
    assert "YYYY-MM-DD" in um.problem(meta(date="2026.11.20"))
    assert "없는 날" in um.problem(meta(date="2026-02-30"))
    assert "공개 등급" in um.problem(meta(visibility="L4"))
    assert "가려 달라는 요청" in um.problem(meta(mask_request=""))
    assert "#" in um.problem(meta(memo="메모 # 설명"))
    assert "줄바꿈" in um.problem(meta(nickname="감\n자"))
    assert "50자" in um.problem(meta(nickname="가" * 51))
    assert "'있음'일 때만" in um.problem(meta(mask_request="no", mask_note="학교 이름"))


def test_title_line():
    text = um.apply(BODY, meta(title="졸업생 인터뷰 (2026-11-20)"))
    _, values, _ = split_header(textlib.lines_of(text))
    assert text.startswith("---\n제목: 졸업생 인터뷰 (2026-11-20)\n인터뷰날짜: 2026-11-20\n")
    assert values["title"] == "졸업생 인터뷰 (2026-11-20)"
    assert "제목" not in um.apply(BODY, meta())  # 비우면 줄을 만들지 않는다 (지금과 같다)
    assert "100자" in um.problem(meta(title="가" * 101))
    assert "#" in um.problem(meta(title="인터뷰 #1"))


def test_standardize_keeps_the_meta_header_on_top():
    raw = "하루 / 00:01\n안녕하세요.\n감자 / 00:05\n재밌었어요.\n하루 / 00:09\n네 그렇군요."
    std = standardize(um.apply(raw, meta(nickname="감자")))
    assert std.text.startswith("---\n인터뷰날짜: 2026-11-20\n별명: 감자\n")
    assert std.report.header["nickname"] == "감자" and std.report.format == "speaker_time"


# ---------------------------------------------------------------- 별명과 '가리기' 글자가 겹칠 때 (#101: 가리기는 머리말까지 원문 전체)
def _clean(text: str, mask_text: str) -> list[str]:
    lines = textlib.lines_of(text)
    found = Finding(id="f001", kind="pii", start=len(lines), end=len(lines), text=mask_text, action="mask")
    return apply(lines, [found])[0]


def test_nickname_survives_when_the_masked_name_is_longer():
    """실명 '김감자'를 가려도 별명 '감자'는 그대로다 (가릴 글자가 별명보다 길다)."""
    text = um.apply("감자: 저는 김감자예요.", meta(nickname="감자"))
    out = _clean(text, "김감자")
    assert "별명: 감자" in out and out[-1] == "감자: 저는 ○○예요."


def test_nickname_is_masked_when_it_contains_the_masked_text():
    """가릴 글자가 별명 안에 들어 있으면 머리말의 별명도 ○○가 된다 (지금 동작. 화면에서 미리 보기로 보인다)."""
    text = um.apply("하루: 감자 씨 안녕하세요.", meta(nickname="감자"))
    out = _clean(text, "감자")
    assert "별명: ○○" in out
