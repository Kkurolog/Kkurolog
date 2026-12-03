"""학생 화면 멘토 목록 저장 (services/mentors.py 의 LIST_CACHE_SECONDS). 가짜 저장소만 쓴다."""

from app.services import mentors as mentor_service
from tests.test_admin import client, env, headers  # noqa: F401  (fixture 를 같이 쓴다)


class CountingStore:
    """test_admin 의 가짜 저장소를 감싸 list_mentors 를 몇 번 불렀는지 센다."""

    def __init__(self, inner):
        self.inner, self.reads = inner, 0

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def list_mentors(self):
        self.reads += 1
        return self.inner.list_mentors()


def counting(env, monkeypatch):  # noqa: F811
    from app.mail import store as store_module

    store = CountingStore(env["store"])
    monkeypatch.setattr(store_module, "get_store", lambda: store)
    return store


def names():
    return [m["name"] for m in client.get("/mentors").json()]


def test_student_list_reads_db_once_within_cache_time(env, monkeypatch):  # noqa: F811
    store = counting(env, monkeypatch)
    first = names()
    assert names() == first and client.post("/mentors/recommend", json={"question": "창업"}).status_code == 200
    assert store.reads == 1


def test_cache_expires(env, monkeypatch):  # noqa: F811
    store = counting(env, monkeypatch)
    names()
    clock = {"t": 1_000_000.0}
    monkeypatch.setattr(mentor_service.time, "monotonic", lambda: clock["t"])
    mentor_service.clear_cache()
    names()
    clock["t"] += mentor_service.LIST_CACHE_SECONDS + 1
    names()
    assert store.reads == 3


def test_admin_edit_shows_right_away(env, headers, monkeypatch):  # noqa: F811
    counting(env, monkeypatch)
    assert "새벽" in names()
    res = client.patch("/admin/mentors/mt-01", json={"consent": False, "available": False}, headers=headers)
    assert res.status_code == 200
    assert "새벽" not in names()  # 동의를 끄면 저장해 둔 목록을 기다리지 않고 바로 빠진다


def test_contact_lookup_always_reads_fresh(env, monkeypatch):  # noqa: F811
    store = counting(env, monkeypatch)
    names()
    env["store"].mentors = [m for m in env["store"].mentors if m["id"] != "mt-01"]  # DB 에서 직접 지움
    assert mentor_service.get_mentor("mt-01") is None  # 문의 보내기 쪽은 저장을 쓰지 않는다
    assert store.reads == 2


def test_failed_read_is_not_cached(env, monkeypatch):  # noqa: F811
    store = counting(env, monkeypatch)
    env["store"].fail = True
    assert client.get("/mentors").status_code == 502
    env["store"].fail = False
    assert client.get("/mentors").status_code == 200
    assert store.reads == 2
