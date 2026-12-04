"""선배 카드의 근황·택한 길 규칙 (app/ingest/card_labels.py) + 인터뷰 넣기 공개 전 검사. AI·DB 를 부르지 않는다. 글·이름은 지어낸 것."""

from app.ingest.card_labels import banned_words, path_label_problems, status_problems
from app.ingest.draft import build_draft, build_rows, publish_problems
from tests.test_ingest_logic import RAW, ai_result

from app.ingest import text as textlib


def test_status_rules():
    assert status_problems("대학 졸업 준비") == []
    assert status_problems("대학생 · 개발 인턴") == []
    assert status_problems("가" * 12) == [] and any("12자" in m for m in status_problems("가" * 13))  # 상한은 12자
    assert any("적어 주세요" in m for m in status_problems(""))
    assert any("12자" in m for m in status_problems("대학에서 경영학을 배우면서 아르바이트"))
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
    assert any("12자" in m for m in publish_problems(_ready_draft(status_at_interview="스타트업에서 개발자로 일하는 중인 상태"), set()))
    # 기관 이름: 그 인물의 organizations
    problems = publish_problems(_ready_draft(organizations=["별빛상사"], status_at_interview="별빛상사 개발자"), set())
    assert any("이름·학교·회사" in m for m in problems) and not any("별빛상사" in m for m in problems)  # 메시지에 글자를 옮기지 않는다
    # 개인정보 의심 글자, 별명
    draft = _ready_draft(path_label="차슈가 개발자로 취업한 길")
    assert any("택한 길에 이름" in m for m in publish_problems(draft, set()))


EXISTING = {"p-momo": {"id": "p-momo", "nickname": "모모", "path_label": "쉬어 가며 진로를 정한 길", "path_summary": "거캠 엑시트 → 1년 여행",
                       "organizations": ["달빛여행사"], "career_paths": ["gap_year"], "career_fields": ["design_art"],
                       "path_detail": [], "field_detail": ["일러스트"], "as_of_date": "2022-05-01"}}


def _linked_draft(**momo_changes):
    draft = _ready_draft()
    momo = next(p for p in draft.people if p.ref == "S3")
    momo.link, momo.person_id = "existing", "p-momo"
    for key, value in momo_changes.items():
        setattr(momo, key, value)
    return draft, momo


def test_linking_without_update_leaves_the_person_alone():
    """'있는 인물에 연결' + 갱신 끔: 인물 정보는 그대로. 초안에 택한 길이 적혀 있어도 보내지 않는다. 근황은 이 글의 값."""
    draft, _ = _linked_draft(path_label="여행하며 방향을 찾는 길")
    assert publish_problems(draft, set(EXISTING), EXISTING) == []
    _, people, chunks = build_rows("up-x", draft, EXISTING)
    assert next(p for p in people if p["id"] == "p-momo") == {
        "id": "p-momo", "is_new": False, "update": False, "path_label": "", "status_at_interview": "여행 · 진로 탐색"}
    momo_chunk = next(c for c in chunks if c["person_id"] == "p-momo")
    assert momo_chunk["career_paths"] == ["gap_year"] and "거캠 엑시트 → 1년 여행" in momo_chunk["embed_text"]  # DB 값 그대로

    # 택한 길이 아직 없는 인물이면 그것만 채운다 (비어 있으면 공개할 수 없다)
    no_label = {"p-momo": {**EXISTING["p-momo"], "path_label": None}}
    _, people, _ = build_rows("up-x", draft, no_label)
    assert next(p for p in people if p["id"] == "p-momo")["path_label"] == "여행하며 방향을 찾는 길"
    draft, momo = _linked_draft(path_label="")
    assert any("택한 길을 적어" in m for m in publish_problems(draft, set(no_label), no_label))
    momo.status_at_interview = "달빛여행사 인턴"  # 기존 인물의 기관 이름도 막는다
    assert any("근황에 이름" in m for m in publish_problems(draft, set(EXISTING), EXISTING))


def test_linking_with_update_refreshes_the_person():
    """갱신 켬: 택한 길·경로 한 줄은 이 초안의 값으로, 태그·상세·기관은 기존 값에 합친다. 별명·실명은 보내지 않는다."""
    draft, momo = _linked_draft(update_person=True, path_label="여행 뒤 디자인을 고른 길", path_summary="거캠 엑시트 → 1년 여행 → 디자인 학교",
                                career_paths=["gap_year", "domestic_university"], career_fields=["design_art"], field_detail=["시각 디자인"],
                                organizations=["별빛디자인학교"], real_name="실명")
    assert publish_problems(draft, set(EXISTING), EXISTING) == []
    source, people, chunks = build_rows("up-x", draft, EXISTING)
    row = next(p for p in people if p["id"] == "p-momo")
    assert row == {"id": "p-momo", "is_new": False, "update": True, "path_label": "여행 뒤 디자인을 고른 길",
                   "path_summary": "거캠 엑시트 → 1년 여행 → 디자인 학교", "career_paths": ["gap_year", "domestic_university"], "path_detail": [],
                   "career_fields": ["design_art"], "field_detail": ["시각 디자인"], "organizations": ["별빛디자인학교"],
                   "as_of_date": source["published_at"], "status_at_interview": "여행 · 진로 탐색"}
    assert "nickname" not in row and "real_name" not in row
    # 새 조각은 합친 태그·새 경로 한 줄·합친 기관으로 만든다
    momo_chunk = next(c for c in chunks if c["person_id"] == "p-momo")
    assert momo_chunk["career_paths"] == ["gap_year", "domestic_university"] and momo_chunk["career_fields"] == ["design_art"]
    assert "거캠 엑시트 → 1년 여행 → 디자인 학교" in momo_chunk["embed_text"] and "달빛여행사, 별빛디자인학교" in momo_chunk["embed_text"]


def test_update_needs_valid_values():
    draft, _ = _linked_draft(update_person=True, path_label="", path_summary="")
    problems = publish_problems(draft, set(EXISTING), EXISTING)
    assert any("택한 길을 적어" in m for m in problems) and any("진로 경로 한 줄" in m for m in problems)
    draft, _ = _linked_draft(update_person=True, path_summary="거캠 엑시트 → 여행", path_label="달빛여행사에 들어간 길")
    assert any("택한 길에 이름" in m for m in publish_problems(draft, set(EXISTING), EXISTING))  # 기존 인물의 기관 이름
