"""
'훑기' 단계의 규칙 테스트 (app/ingest/scan.py). AI·DB 를 부르지 않는다. 대본은 모두 지어낸 글이다.
"""

from app.ingest import text as textlib
from app.ingest.scan import AiScan, Finding, ScanState, apply, build_state, problems, wants_masking

RAW = """하루: 안녕하세요, 녹음 시작할게요.

감자: 네 안녕하세요.

하루: 왜 그 학교를 골랐어요?

감자: 근데 이거 그대로 나가는 건 아니죠?

하루: 네, 원하시면 가려 드릴게요.

감자: 솔직히 다른 데는 겉멋만 든 것 같았어요.
그래서 별빛대학교로 갔고, 연락은 gamja@example.com 으로 주세요.

하루: 그렇군요. 그 뒤로는요?

감자: 지금은 재밌게 다니고 있어요.

하루: 오늘 감사합니다. 점심 뭐 드세요?"""
LINES = textlib.lines_of(RAW)


def ai(*findings, note=None) -> AiScan:
    return AiScan.model_validate({"findings": [
        {"text": None, "pii_kind": None, "suggestion": "keep", "reason": "", **f} for f in findings], "note": note})


def finding(**values) -> Finding:
    return Finding(**{"id": "f001", "kind": "trim", "start": 1, "end": 1, **values})


def test_build_state_merges_ai_and_rules():
    state = build_state(LINES, ai(
        {"kind": "trim", "start": 1, "end": 3, "suggestion": "drop", "reason": "인사"},
        {"kind": "requested", "start": 11, "end": 12, "suggestion": "rewrite", "reason": "범위 확인 필요"},
        {"kind": "pii", "start": 12, "end": 12, "text": "별빛대학교", "pii_kind": "school"},
        {"kind": "pii", "start": 12, "end": 12, "text": "달빛대", "pii_kind": "school"},  # 그 줄에 없는 글자
        {"kind": "pii", "start": 12, "end": 12, "text": None},  # 글자가 없는 개인정보 → 버림
        {"kind": "trim", "start": 30, "end": 40},  # 범위 밖 → 버림
        {"kind": "trim", "start": 5, "end": 3},  # 뒤집힘 → 버림
        note="끝에 잡담이 있어요",
    ), model="fake")
    got = [(f.id, f.kind, f.start, f.end, f.text, f.suggestion, f.by) for f in state.findings]
    assert got == [
        ("f001", "trim", 1, 3, "", "drop", "ai"),
        ("f002", "requested", 11, 12, "", "rewrite", "ai"),
        ("f003", "pii", 12, 12, "gamja@example.com", "mask", "rule"),  # 규칙으로 찾은 것이 먼저 들어간다
        ("f004", "pii", 12, 12, "별빛대학교", "mask", "ai"),  # keep 이라고 와도 개인정보는 가리기를 권한다
        ("f005", "pii", 12, 12, "달빛대", "rewrite", "ai"),  # 자동으로 바꿀 수 없으니 고쳐 쓰기
    ]
    assert all(f.action is None for f in state.findings) and state.note == "끝에 잡담이 있어요"


def test_header_lines_are_never_findings():
    lines = ["---", "별명: 감자", "---", "", *LINES]
    state = build_state(lines, ai({"kind": "pii", "start": 2, "end": 2, "text": "감자"},
                                  {"kind": "trim", "start": 5, "end": 5}), model="fake")
    assert [(f.kind, f.start) for f in state.findings][0] == ("trim", 5)
    assert all(f.start > 3 for f in state.findings)


def test_problems_until_everything_is_decided():
    state = ScanState(findings=[
        finding(id="a", kind="trim", start=1, end=3),
        finding(id="b", kind="pii", start=12, end=12, text="별빛대학교"),
    ])
    assert problems(LINES, state) == ["아직 처리를 고르지 않은 곳이 2개 있어요."]
    state.findings[0].action = "drop"
    state.findings[1].action = "mask"
    assert problems(LINES, state) == []

    state.findings[1].text = "달빛대"
    assert "가릴 글자가 그 줄에 없어요" in problems(LINES, state)[0]
    state.findings[1].action = "rewrite"
    assert "고쳐 쓴 글을 적어 주세요" in problems(LINES, state)[0]
    assert all("달빛대" not in p for p in problems(LINES, state))  # 메시지에 원문 글자를 넣지 않는다

    everything = ScanState(findings=[finding(start=1, end=len(LINES), action="drop")])
    assert problems(LINES, everything) == ["처리하고 나면 남는 글이 없어요."]
    assert "범위를 벗어났어요" in problems(LINES, ScanState(findings=[finding(start=90, end=91, action="drop")]))[0]


def test_header_mask_request_must_be_handled():
    header = {"mask_request": "있음 (학교 평가)"}
    assert wants_masking(header) and not wants_masking({"mask_request": "없음"}) and not wants_masking({})
    kept = ScanState(findings=[finding(kind="requested", start=11, end=12, action="keep")])
    assert "가려달라는요청" in problems(LINES, kept, header)[0]
    assert problems(LINES, kept.model_copy(update={"header_ack": True}), header) == []
    done = ScanState(findings=[finding(kind="requested", start=11, end=12, action="rewrite", replacement="다른 곳과 잘 안 맞았어요.")])
    assert problems(LINES, done, header) == []


def test_apply_drop_rewrite_mask():
    out, stats = apply(LINES, [
        finding(id="a", kind="trim", start=1, end=4, action="drop"),
        finding(id="b", kind="consent_talk", start=7, end=10, action="drop"),
        finding(id="c", kind="requested", start=11, end=11, action="rewrite", replacement="다른 곳은 저와 잘 안 맞았어요."),
        finding(id="d", kind="pii", start=12, end=12, text="별빛대학교", action="mask", replacement="○○대"),
        finding(id="e", kind="pii", start=12, end=12, text="gamja@example.com", action="mask"),
        finding(id="f", kind="trim", start=18, end=18, action="keep"),
        finding(id="g", kind="sensitive", start=16, end=16),  # 아직 안 고름 → 건드리지 않는다
    ], carry_labels=True)
    assert out == [
        "하루: 왜 그 학교를 골랐어요?",
        "",
        "감자: 다른 곳은 저와 잘 안 맞았어요.",  # 고쳐 쓴 글에 말머리가 이어진다
        "그래서 ○○대로 갔고, 연락은 ○○ 으로 주세요.",
        "",
        "하루: 그렇군요. 그 뒤로는요?",
        "",
        "감자: 지금은 재밌게 다니고 있어요.",
        "",
        "하루: 오늘 감사합니다. 점심 뭐 드세요?",
    ]
    assert stats.model_dump() == {"dropped_lines": 8, "masked": 2, "rewritten": 1, "kept": 1}


def test_apply_keeps_speaker_when_first_line_dropped():
    out, _ = apply(LINES, [finding(start=11, end=11, action="drop")], carry_labels=True)
    assert "감자: 그래서 별빛대학교로 갔고, 연락은 gamja@example.com 으로 주세요." in out
    plain, _ = apply(LINES, [finding(start=11, end=11, action="drop")])
    assert "그래서 별빛대학교로 갔고, 연락은 gamja@example.com 으로 주세요." in plain  # 일반 글에서는 말머리를 옮기지 않는다


def test_apply_overlap_drop_wins():
    out, stats = apply(["가", "나", "다"], [
        finding(id="a", start=1, end=2, action="drop"),
        finding(id="b", kind="requested", start=2, end=3, action="rewrite", replacement="라"),
        finding(id="c", kind="pii", start=1, end=3, text="다", action="mask"),
    ])
    assert out == ["라"] and stats.dropped_lines == 2 and stats.masked == 0


def test_masked_name_does_not_come_back_in_a_carried_label():
    """말머리의 이름을 가렸는데 그 줄을 빼거나 고쳐 쓰면, 다음 줄로 옮긴 말머리에서도 가려져 있어야 한다."""
    lines = ["홍길동: 저는 그 회사에 다녔는데", "사장님이 좀 이상했어요", "그래서 그만뒀어요", "", "진행: 그렇군요"]
    name = finding(id="n", kind="pii", start=1, end=3, text="홍길동", action="mask")
    out, _ = apply(lines, [name, finding(id="d", kind="sensitive", start=1, end=2, action="drop")], carry_labels=True)
    assert out[0] == "○○: 그래서 그만뒀어요"
    out, _ = apply(lines, [name, finding(id="r", kind="requested", start=1, end=2, action="rewrite", replacement="맞지 않았어요")],
                   carry_labels=True)
    assert out[0] == "○○: 맞지 않았어요" and not any("홍길동" in line for line in out)


def test_masks_also_apply_inside_rewritten_text():
    """원문을 붙여 넣고 고친 글에 가린 글자가 남아 있으면, 그 범위 줄의 가리기가 고친 글에도 적용된다."""
    lines = ["감자: 별빛상사에서 일했어요", "그때 별빛상사 분위기가 안 좋았어요", "진행: 그렇군요"]
    out, stats = apply(lines, [
        finding(id="m", kind="pii", start=1, end=2, text="별빛상사", action="mask", replacement="한 회사"),
        finding(id="r", kind="requested", start=2, end=2, action="rewrite", replacement="그때 별빛상사 일은 힘들었어요"),
    ])
    assert out == ["감자: 한 회사에서 일했어요", "그때 한 회사 일은 힘들었어요", "진행: 그렇군요"]
    assert stats.masked == 2 and stats.rewritten == 1


def test_masking_a_name_masks_it_everywhere_except_kept_lines():
    """개인정보를 가리기로 고르면 AI가 한 줄만 찾았어도 원문 전체에서 가린다. '그대로'로 고른 줄만 뺀다."""
    lines = ["감자: 별빛상사에 다녔어요", "별빛상사 일은 힘들었어요", "진행: 별빛상사요?", "감자: 별빛상사 앞 카페요"]
    found = finding(id="m", kind="pii", start=1, end=1, text="별빛상사", action="mask", replacement="한 회사")
    out, stats = apply(lines, [found])
    assert out == ["감자: 한 회사에 다녔어요", "한 회사 일은 힘들었어요", "진행: 한 회사요?", "감자: 한 회사 앞 카페요"]
    assert stats.masked == 4
    keep = finding(id="k", kind="pii", start=4, end=4, text="별빛상사", action="keep")
    out, _ = apply(lines, [found, keep])
    assert out[3] == "감자: 별빛상사 앞 카페요" and out[1] == "한 회사 일은 힘들었어요"


def test_non_pii_mask_stays_in_its_range():
    lines = ["가 나", "가 나"]
    out, _ = apply(lines, [finding(id="r", kind="requested", start=1, end=1, text="나", action="mask")])
    assert out == ["가 ○○", "가 나"]


def test_rule_findings_survive_the_limit():
    """AI 가 MAX_FINDINGS 만큼 찾아도 규칙으로 찾은 전화번호·메일은 빠지지 않는다."""
    from app.ingest.scan import MAX_FINDINGS

    lines = [f"감자: 이야기 {i}" for i in range(MAX_FINDINGS + 5)] + ["감자: 연락은 gamja@example.com"]
    many = [{"kind": "trim", "start": i, "end": i, "suggestion": "drop"} for i in range(1, MAX_FINDINGS + 5)]
    state = build_state(lines, ai(*many), model="fake")
    assert len(state.findings) == MAX_FINDINGS
    assert any(f.by == "rule" and f.text == "gamja@example.com" for f in state.findings)


def test_overlapping_rewrites_are_a_problem():
    """같은 줄을 두 곳에서 고쳐 쓰면 apply() 는 앞의 것만 쓴다 → 확정 전에 막는다 (사람이 모르게 고친 글이 사라지지 않게)."""
    a = finding(id="a", kind="pii", start=5, end=5, text="왜", action="rewrite", replacement="하루: 그 학교를 고른 이유는요?")
    b = finding(id="b", kind="pii", start=5, end=5, text="학교", action="rewrite", replacement="하루: 왜 골랐어요?")
    msgs = problems(LINES, ScanState(findings=[a, b]))
    assert len(msgs) == 1 and "5번째 줄: 고쳐 쓰기가 다른 곳과 겹쳐요" in msgs[0]
    assert problems(LINES, ScanState(findings=[a, b.model_copy(update={"action": "keep"})])) == []
    wide = finding(id="c", kind="sensitive", start=3, end=6, action="rewrite", replacement="고친 글")
    assert len(problems(LINES, ScanState(findings=[a, wide]))) == 1  # 범위가 일부만 겹쳐도
    apart = finding(id="d", kind="sensitive", start=6, end=7, action="rewrite", replacement="고친 글")
    assert problems(LINES, ScanState(findings=[a, apart])) == []
