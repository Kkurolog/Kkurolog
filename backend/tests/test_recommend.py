"""POST /mentors/recommend 테스트."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def recommend(question: str) -> dict:
    res = client.post("/mentors/recommend", json={"question": question})
    assert res.status_code == 200
    return res.json()


def test_recommend_matches_keywords():
    data = recommend("창업하다가 대학에 다시 가게 된 이야기가 궁금해")
    assert data["is_fallback"] is False
    ids = [r["mentor"]["id"] for r in data["recommendations"]]
    assert ids[0] == "mt-01"  # 창업 후 진학 멘토가 가장 먼저
    assert all(r["reason"] for r in data["recommendations"])


def test_recommend_at_most_three_and_only_available():
    data = recommend("해외 대학 유학 영어 에세이 장학금")
    assert 1 <= len(data["recommendations"]) <= 3
    for r in data["recommendations"]:
        assert r["mentor"]["available"] is True  # mt-05 (연락 불가)는 추천하지 않는다


def test_recommend_fallback_when_no_match():
    data = recommend("오늘 점심 뭐 먹지")
    assert data["is_fallback"] is True
    assert 1 <= len(data["recommendations"]) <= 3
    assert "딱 맞는 경험" in data["recommendations"][0]["reason"]  # 다양한 경험이 있다고 지어내지 않는다
    assert all(r["matched_tags"] == [] for r in data["recommendations"])  # 맞지 않은 태그는 보이지 않는다


def test_matched_tags_are_only_tags_that_matched_the_question():
    """카드의 태그는 그 멘토의 경험 태그·경로 가운데 이번 질문과 실제로 맞은 것만 (질문과 상관없는 앞 태그가 아니라)."""
    data = recommend("창업을 해본 선배들은 어떤 시행착오를 겪었어?")
    assert data["recommendations"]
    for r in data["recommendations"]:
        assert r["matched_tags"] and all("창업" in t for t in r["matched_tags"])
        assert len(r["matched_tags"]) <= 2


def test_mentor_matched_only_by_added_words_is_dropped_when_question_words_match():
    """학생의 말로 맞은 멘토가 있으면, 답변 속 선배의 길(덧붙인 말)로만 맞은 멘토는 끼지 않는다."""
    plain = [r["mentor"]["id"] for r in recommend("창업을 해본 선배들은 어떤 시행착오를 겪었어?")["recommendations"]]
    data = recommend("창업을 해본 선배들은 어떤 시행착오를 겪었어? ‖ 대학 진학")
    assert [r["mentor"]["id"] for r in data["recommendations"]] == plain
    for r in data["recommendations"]:
        assert all("대학" not in t for t in r["matched_tags"])  # 학생의 말로 맞은 태그가 먼저다


def test_added_words_still_recommend_when_question_words_match_nothing():
    """학생의 말로 맞은 멘토가 없으면, 덧붙인 말(답변 속 선배의 길)로 고르고 그 태그를 보여 준다."""
    data = recommend("그 선배처럼 하려면 뭘 준비해야 해? ‖ 해외 대학")
    assert data["is_fallback"] is False and data["recommendations"]
    for r in data["recommendations"]:
        assert "찾는 길과 닮은" in r["reason"]
        assert all(t == "해외 대학" for t in r["matched_tags"])  # '대학' 한 낱말만 겹친 '국내 대학'·'미국 대학'은 보이지 않는다
    assert data["recommendations"][0]["matched_tags"] == ["해외 대학"]


def test_recommend_never_exposes_hidden_data():
    # mt-10 은 동의하지 않은 멘토. 태그가 많아도 절대 나오면 안 된다
    for question in ["취업 창업 개발 디자인", "아무 말"]:
        res = client.post("/mentors/recommend", json={"question": question})
        assert "mt-10" not in res.text
        assert "@example.com" not in res.text


def test_recommend_rejects_empty_question():
    res = client.post("/mentors/recommend", json={"question": ""})
    assert res.status_code == 422


def test_recommend_does_not_send_admin_summary():
    """채팅 추천에는 관리자용 소개 글(summary)을 싣지 않는다 (학생 화면이 쓰지 않는다). 목록(/mentors)은 그대로."""
    for question in ["창업하다가 대학에 다시 가게 된 이야기가 궁금해", "오늘 점심 뭐 먹지"]:  # 맞는 멘토 / 기본 추천
        for r in recommend(question)["recommendations"]:
            assert "summary" not in r["mentor"]
            assert {"id", "name", "path_summary", "career_paths", "available", "avatar_id"} <= set(r["mentor"])
    assert "summary" in client.get("/mentors").json()[0]
