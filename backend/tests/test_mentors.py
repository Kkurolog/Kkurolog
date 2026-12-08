"""GET /mentors 테스트. 실행: backend 폴더에서 `pytest`"""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_mentors_returns_list():
    res = client.get("/mentors")
    assert res.status_code == 200
    mentors = res.json()
    assert len(mentors) >= 8
    assert {"id", "name", "exit_year", "career_paths", "tags", "topics", "available"} <= mentors[0].keys()


def test_mentors_hides_email_and_consent():
    for mentor in client.get("/mentors").json():
        assert "email" not in mentor
        assert "consent" not in mentor
    # 응답 전체 어디에도 이메일 주소가 섞여 있지 않아야 한다
    assert "@example.com" not in client.get("/mentors").text


def test_mentors_excludes_not_consented():
    ids = [m["id"] for m in client.get("/mentors").json()]
    assert "mt-10" not in ids  # mt-10 은 참여 동의 false


def test_mentors_have_stable_avatar():
    first = {m["id"]: m["avatar_id"] for m in client.get("/mentors").json()}
    again = {m["id"]: m["avatar_id"] for m in client.get("/mentors").json()}
    assert first == again  # 같은 멘토는 매번 같은 그림
    assert set(first.values()) <= {f"avatar-{n}" for n in range(1, 8)}


def test_mentor_list_order_alumni_first_team_last(monkeypatch):
    """연락 가능한 졸업생 멘토 → 연락 안 받는 멘토 → 팀원 멘토(연락 가능해도) 순. 같은 묶음은 원래 순서."""
    from app.services import mentors as mentor_service

    base = [m for m in mentor_service._load_all_mentors() if m["consent"]][0]
    rows = [
        {**base, "id": "mt-03", "available": True},  # 팀원
        {**base, "id": "mt-a1", "available": False},
        {**base, "id": "mt-a2", "available": True},
        {**base, "id": "mt-01", "available": True},  # 팀원
        {**base, "id": "mt-a3", "available": True},
    ]
    monkeypatch.setattr(mentor_service, "_consented_mentors", lambda cached=False: rows)
    assert [m.id for m in mentor_service.list_mentors()] == ["mt-a2", "mt-a3", "mt-a1", "mt-03", "mt-01"]
