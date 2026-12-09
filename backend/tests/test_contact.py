"""POST /contact-requests 테스트."""

from fastapi.testclient import TestClient

from app import config
from app.main import app

client = TestClient(app)

VALID = {
    "mentor_id": "mt-01",
    "sender_name": "하늘",
    "reply_email": "student@example.org",
    "subject": "창업 고민 질문드려요",
    "message": "창업을 먼저 하신 이유가 궁금해요. 이야기 들려주실 수 있을까요?",
}


def post(**changes):
    return client.post("/contact-requests", json={**VALID, **changes})


def test_contact_success():
    res = post()
    assert res.status_code == 201
    data = res.json()
    assert data["status"] == "delivered"
    assert "새벽" in data["message"]
    assert "mentor01@example.com" not in res.text  # 멘토 이메일은 응답에 없다


def test_contact_invalid_email():
    for bad in ["not-an-email", "a@b", "a b@c.com", ""]:
        assert post(reply_email=bad).status_code == 422


def test_contact_length_limits():
    assert post(sender_name="").status_code == 422
    assert post(sender_name="가" * 31).status_code == 422
    assert post(subject="   ").status_code == 422  # 공백만 있으면 빈 값
    assert post(subject="가" * 101).status_code == 422
    assert post(message="짧아요").status_code == 422
    assert post(message="가" * 2001).status_code == 422


def test_contact_unknown_mentor():
    assert post(mentor_id="mt-999").status_code == 404


def test_contact_not_consented_mentor_is_treated_as_unknown():
    assert post(mentor_id="mt-10").status_code == 404


def test_contact_unavailable_mentor():
    assert post(mentor_id="mt-05").status_code == 409


# ---------------------------------------------------------------------------
# 호출 횟수 제한 (rate_limit.limit_contact): 답장 메일 주소를 바꿔 적어도 IP·전체 기준으로 막힌다
# ---------------------------------------------------------------------------


def test_contact_ip_minute_limit_ignores_changed_email(monkeypatch):
    """같은 IP 에서 답장 메일 주소만 바꿔 가며 보내도 분당 상한에서 막힌다."""
    monkeypatch.setattr(config, "CONTACT_LIMIT_IP_PER_MINUTE", 2)
    assert post(reply_email="a@example.org").status_code == 201
    assert post(reply_email="b@example.org").status_code == 201
    blocked = post(reply_email="c@example.org")
    assert blocked.status_code == 429
    assert "문의" in blocked.json()["detail"]  # 질문용 문구가 아니라 문의용 문구
    assert "Retry-After" in blocked.headers


def test_contact_ip_day_limit(monkeypatch):
    monkeypatch.setattr(config, "CONTACT_LIMIT_IP_PER_MINUTE", 0)
    monkeypatch.setattr(config, "CONTACT_LIMIT_IP_PER_DAY", 2)
    assert post().status_code == 201
    assert post().status_code == 201
    blocked = post()
    assert blocked.status_code == 429 and "내일" in blocked.json()["detail"]


def test_contact_global_day_limit(monkeypatch):
    monkeypatch.setattr(config, "CONTACT_LIMIT_IP_PER_MINUTE", 0)
    monkeypatch.setattr(config, "CONTACT_LIMIT_GLOBAL_PER_DAY", 1)
    assert post().status_code == 201
    blocked = post()
    assert blocked.status_code == 429 and "내일" in blocked.json()["detail"]


def test_contact_limit_does_not_count_rejected_requests(monkeypatch):
    """없는 멘토·연락 불가 멘토·입력 오류로 끝난 요청은 세지 않는다 (메일이 나가지 않았다)."""
    monkeypatch.setattr(config, "CONTACT_LIMIT_IP_PER_MINUTE", 1)
    assert post(mentor_id="mt-99").status_code == 404
    assert post(reply_email="not-an-email").status_code == 422
    assert post().status_code == 201
    assert post().status_code == 429


def test_contact_limit_is_separate_from_ask(monkeypatch):
    """문의를 보냈다고 질문 횟수가 줄지 않는다 (카운터가 따로다)."""
    monkeypatch.setattr(config, "CONTACT_LIMIT_IP_PER_MINUTE", 1)
    monkeypatch.setattr(config, "RATE_LIMIT_IP_PER_MINUTE", 1)
    assert post().status_code == 201
    assert client.post("/ask", json={"question": "안녕"}).status_code == 200
    assert post().status_code == 429
