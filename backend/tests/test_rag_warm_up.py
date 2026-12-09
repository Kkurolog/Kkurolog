"""
서버가 뜰 때 RAG 파이프라인을 미리 만드는 것 (services/answer.warm_up_rag_pipeline, main.py lifespan).
진짜 파이프라인은 만들지 않는다: build_pipeline_from_env 를 가짜로 바꿔 끼운다 (API 키·패키지 없이 돈다).
"""

import threading
import time

from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.rag import pipeline as pipeline_module
from app.services import answer as answer_service


class Builder:
    """build_pipeline_from_env 대신 끼우는 가짜. 몇 번 불렸는지 센다."""

    def __init__(self, delay: float = 0.0, fail: bool = False) -> None:
        self.calls, self.delay, self.fail = 0, delay, fail

    def __call__(self, **_):
        self.calls += 1
        time.sleep(self.delay)
        if self.fail:
            raise RuntimeError("키 없음")
        return object()


def use_builder(monkeypatch, enabled=True, **options) -> Builder:
    builder = Builder(**options)
    monkeypatch.setattr(config, "RAG_ENABLED", enabled)
    monkeypatch.setattr(answer_service, "_pipeline", None)
    monkeypatch.setattr(pipeline_module, "build_pipeline_from_env", builder)
    return builder


def test_warm_up_builds_once_and_first_question_reuses_it(monkeypatch):
    builder = use_builder(monkeypatch)
    assert answer_service.warm_up_rag_pipeline() is True
    warmed = answer_service.get_rag_pipeline()
    assert warmed is not None and answer_service.get_rag_pipeline() is warmed
    assert builder.calls == 1  # 첫 질문 때 다시 만들지 않는다


def test_warm_up_does_nothing_in_demo_mode(monkeypatch):
    builder = use_builder(monkeypatch, enabled=False)
    assert answer_service.warm_up_rag_pipeline() is False
    assert builder.calls == 0


def test_warm_up_failure_is_swallowed_and_first_question_retries(monkeypatch):
    """미리 만들다 실패해도 오류를 내지 않는다 (서버는 떠야 한다). 첫 질문 때 다시 만든다."""
    builder = use_builder(monkeypatch, fail=True)
    assert answer_service.warm_up_rag_pipeline() is False
    builder.fail = False
    assert answer_service.get_rag_pipeline() is not None
    assert builder.calls == 2


def test_question_during_warm_up_waits_instead_of_building_again(monkeypatch):
    """미리 만드는 중에 질문이 와도 두 번 만들지 않는다 (작은 서버에서 두 번 만들면 둘 다 느려진다)."""
    builder = use_builder(monkeypatch, delay=0.2)
    thread = answer_service.start_rag_warm_up()
    time.sleep(0.05)  # 미리 만들기가 시작된 뒤
    first = answer_service.get_rag_pipeline()
    thread.join(timeout=5)
    assert builder.calls == 1 and first is answer_service.get_rag_pipeline()


def test_server_start_warms_up_in_background(monkeypatch):
    """서버가 뜰 때(lifespan) 미리 만들기를 시작한다. 만드는 동안에도 서버는 뜨고 /health 는 바로 답한다."""
    builder = use_builder(monkeypatch)
    release = threading.Event()
    slow_build = builder.__call__

    def blocked_build(**options):
        release.wait(timeout=5)  # 테스트가 풀어 줄 때까지 '만드는 중'
        return slow_build(**options)

    monkeypatch.setattr(pipeline_module, "build_pipeline_from_env", blocked_build)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert answer_service._pipeline is None  # 아직 만드는 중인데도 서버는 답했다
        release.set()
        deadline = time.time() + 5
        while answer_service._pipeline is None and time.time() < deadline:
            time.sleep(0.02)
    assert builder.calls == 1 and answer_service._pipeline is not None


def test_server_start_in_demo_mode_builds_nothing(monkeypatch):
    builder = use_builder(monkeypatch, enabled=False)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
    assert builder.calls == 0
