"""모든 테스트에 공통으로 적용되는 설정."""

import pytest

from app import config
from app.admin.auth import login_limiter
from app.rate_limit import ask_limiter, contact_limiter, feedback_limiter
from app.services import answer as answer_service


@pytest.fixture(autouse=True)
def rag_off_by_default(monkeypatch):
    """
    테스트는 항상 demo 답변으로 시작한다. 내 .env 에 RAG_ENABLED=true 가 있어도
    pytest 가 실제 OpenAI·Claude 를 부르지 않게 한다 (느려지고 비용이 나간다).
    RAG 를 확인하는 테스트는 가짜 파이프라인을 끼우면서 직접 켠다 (test_ask.py 의 use_fake_pipeline).
    """
    monkeypatch.setattr(config, "RAG_ENABLED", False)
    monkeypatch.setattr(answer_service, "_pipeline", None)


@pytest.fixture(autouse=True)
def reset_rate_limit():
    """테스트마다 호출 횟수 카운터를 0으로 되돌린다. (앞 테스트의 호출이 뒤 테스트를 막지 않게)"""
    for limiter in (ask_limiter, feedback_limiter, contact_limiter, login_limiter):
        limiter.reset()
    yield
    for limiter in (ask_limiter, feedback_limiter, contact_limiter, login_limiter):
        limiter.reset()


@pytest.fixture(autouse=True)
def mail_disabled_by_default(monkeypatch):
    """
    내 .env 에 MAIL_ENABLED=true 와 실제 키가 있어도, 테스트는 기본으로 demo 모드(JSON 멘토, 메일 안 보냄)로 돈다.
    진짜 Supabase·메일 웹앱은 절대 부르지 않는다. 메일 기능 테스트(test_mail_*.py)는 가짜를 끼워서 따로 켠다.
    """
    for name in ("MAIL_ENABLED", "SUPABASE_URL", "SUPABASE_KEY", "APPS_SCRIPT_URL", "APPS_SCRIPT_API_KEY",
                 "MAIL_WEBHOOK_SECRET", "ADMIN_PASSWORD", "IMPORT_SCAN_STAGE"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def fresh_mentor_cache():
    """학생 화면 멘토 목록 저장(services/mentors.py)을 테스트마다 비운다 (앞 테스트의 가짜 멘토가 남지 않게)."""
    from app.services import mentors

    mentors.clear_cache()
    yield
    mentors.clear_cache()


@pytest.fixture(autouse=True)
def ask_log_defaults(monkeypatch):
    """
    질문 기록(app/asklog)도 내 .env 와 상관없이 기본값으로 시작한다.
    위에서 SUPABASE_URL·KEY 를 지웠으므로 테스트의 질문이 진짜 ask_logs 표에 들어가는 일은 없다.
    기록을 확인하는 테스트(test_ask_log.py)는 가짜 저장소를 끼운다.
    """
    from app.asklog import recorder

    for name in ("ASK_LOG_ENABLED", "ASK_LOG_RETENTION_DAYS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(recorder, "_last_purge_day", "")
