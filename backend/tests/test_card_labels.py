"""선배 카드의 근황·택한 길 규칙 (app/ingest/card_labels.py) + 인터뷰 넣기 공개 전 검사. AI·DB 를 부르지 않는다. 글·이름은 지어낸 것."""

from app.ingest.card_labels import banned_words, path_label_problems, status_problems
from app.ingest.draft import build_draft, build_rows, publish_problems
from tests.test_ingest_logic import RAW, ai_result

from app.ingest import text as textlib


def test_status_rules():
    assert status_problems("대학 졸업 준비") == []
    assert status_problems("대학 재학 · 개발 인턴") == []
    assert any("적어 주세요" in m for m in status_problems(""))
    assert any("15자" in m for m in status_problems("대학에서 경영학을 배우면서 아르바이트"))
    assert any("명사" in m for m in status_problems("대학에 다니고 있어요"))
    assert any("명사" in m for m in status_problems("졸업을 준비한다."))
    assert any("이름" in m for m in status_problems("별빛대 재학", ["별빛대"]))
    assert any("이름" in m for m in status_problems("별빛 상사 인턴", ["별빛상사"]))  # 띄어 써도 잡는다


def test_path_label_rules():
    assert path_label_problems("검정고시로 대학에 간 길") == []
    assert any("8~16자" in m for m in path_label_problems("창업한 길"))
    assert any("8~16자" in m for m in path_label_problems("여러 일을 해 보며 천천히 방향을 찾아간 길"))
    assert any("명사" in m for m in path_label_problems("검정고시로 대학에 갔어요"))
    assert any("이름" in m for m in path_label_problems("감자가 대학에 간 길", ["감자"]))
    assert any("적어 주세요" in m for m in path_label_problems("  "))


def test_banned_words_cleanup():
    words = banned_words(["별빛대학교", "거꾸로캠퍼스", "", "A"], ["○○", "별빛상사", "별빛대학교"])
    assert words == ["별빛대학교", "별빛상사"]  # 거캠·한 글자·가림 표시는 뺀다, 긴 것부터
    assert status_problems("거캠 졸업 준비", words) == []


def _ready_draft(**person_changes):
    lines = textlib.lines_of(RAW)
    draft = build_draft(lines, ai_result(), filename="a.txt", id_suffix="20261125-a1b2c3", model="fake")
    draft.pii_checked = True
    for p in draft.people:
        p.confirmed = True
    for c in draft.chunks:
        c.confirmed = True
        c.topics = c.topics or ["advice"]
    cha = next(p for p in draft.people if p.ref == "S2")
    for key, value in person_changes.items():
        setattr(cha, key, value)
    return draft


def test_ai_draft_values_reach_the_draft_and_the_rows():
    draft = _ready_draft()
    cha = next(p for p in draft.people if p.ref == "S2")
    assert (cha.path_label, cha.status_at_interview) == ("바로 개발자로 취업한 길", "스타트업 개발자")
    assert next(p for p in draft.people if p.role == "interviewer").path_label == ""  # 졸업생만 쓴다
    assert publish_problems(draft, set()) == []
    _, people, _ = build_rows("up-x", draft, {})
    row = next(p for p in people if p["id"] == cha.person_id)
    assert (row["path_label"], row["status_at_interview"]) == ("바로 개발자로 취업한 길", "스타트업 개발자")


def test_publish_is_blocked_until_both_are_valid():
    assert any("근황을 적어" in m for m in publish_problems(_ready_draft(status_at_interview=""), set()))
    assert any("택한 길을 적어" in m for m in publish_problems(_ready_draft(path_label=""), set()))
    assert any("15자" in m for m in publish_problems(_ready_draft(status_at_interview="스타트업에서 개발자로 일하는 중인 상태"), set()))
    # 기관 이름: 그 인물의 organizations
    problems = publish_problems(_ready_draft(organizations=["별빛상사"], status_at_interview="별빛상사 개발자"), set())
    assert any("이름·학교·회사" in m for m in problems) and not any("별빛상사" in m for m in problems)  # 메시지에 글자를 옮기지 않는다
    # 개인정보 의심 글자, 별명
    draft = _ready_draft(path_label="차슈가 개발자로 취업한 길")
    assert any("택한 길에 이름" in m for m in publish_problems(draft, set()))


def test_existing_person_keeps_or_overwrites_path_label():
    """'있는 인물에 연결': 비워 두면 기존 택한 길 그대로, 적으면 그 값으로 바꾼다. 근황은 이 글의 값이라 꼭 필요하다."""
    existing = {"p-momo": {"id": "p-momo", "nickname": "모모", "path_label": "쉬어 가며 진로를 정한 길", "organizations": ["달빛여행사"]}}
    draft = _ready_draft()
    momo = next(p for p in draft.people if p.ref == "S3")
    momo.link, momo.person_id, momo.path_label = "existing", "p-momo", ""
    assert publish_problems(draft, set(existing), existing) == []
    _, people, _ = build_rows("up-x", draft, existing)
    assert next(p for p in people if p["id"] == "p-momo") == {"id": "p-momo", "is_new": False, "path_label": "", "status_at_interview": "여행 · 진로 탐색"}

    momo.path_label = "여행하며 방향을 찾는 길"  # 고치면 덮어쓴다
    assert publish_problems(draft, set(existing), existing) == []
    _, people, _ = build_rows("up-x", draft, existing)
    assert next(p for p in people if p["id"] == "p-momo")["path_label"] == "여행하며 방향을 찾는 길"

    momo.path_label = ""
    no_label = {"p-momo": {**existing["p-momo"], "path_label": None}}  # 기존 값이 없으면 적어야 한다
    assert any("택한 길을 적어" in m for m in publish_problems(draft, set(no_label), no_label))
    momo.status_at_interview = "달빛여행사 인턴"  # 기존 인물의 기관 이름도 막는다
    assert any("근황에 이름" in m for m in publish_problems(draft, set(existing), existing))
