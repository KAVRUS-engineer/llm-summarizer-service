"""Тесты TTLCache: TTL-истечение, отключение, переполнение, LRU-вытеснение."""
from app.cache.simple_cache import TTLCache


class FakeClock:
    """Подменяет time.monotonic в модуле кеша, чтобы тесты не спали."""
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


def test_ttl_expiration(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr("app.cache.simple_cache.time.monotonic", clock)
    cache = TTLCache(ttl=100)

    cache.set("a", {"v": 1})
    assert cache.get("a") == {"v": 1}

    clock.now += 99.9
    assert cache.get("a") == {"v": 1}  # ещё живёт

    clock.now += 0.2  # перешли TTL
    assert cache.get("a") is None
    assert len(cache._store) == 0  # просроченная запись удалена из хранилища


def test_overwrite_resets_ttl(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr("app.cache.simple_cache.time.monotonic", clock)
    cache = TTLCache(ttl=100)

    cache.set("a", "old")
    clock.now += 60
    cache.set("a", "new")  # перезапись = TTL заново
    clock.now += 60
    assert cache.get("a") == "new"  # суммарно 120с, но TTL отсчитан со второй записи
    clock.now += 41
    assert cache.get("a") is None


def test_disabled_cache():
    cache = TTLCache(ttl=60, enabled=False)
    cache.set("k", "v")
    assert cache.get("k") is None
    assert len(cache._store) == 0  # ничего не хранится вовсе


def test_overflow_evicts_lru():
    cache = TTLCache(ttl=100, max_size=2)
    cache.set("a", 1)
    cache.set("b", 2)
    assert cache.get("a") == 1  # обращение поднимает "a" как самую свежую
    cache.set("c", 3)  # место кончилось — вытесняется "b" (LRU), не "a"
    assert cache.get("b") is None
    assert cache.get("a") == 1
    assert cache.get("c") == 3


def test_overflow_prefers_expired(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr("app.cache.simple_cache.time.monotonic", clock)
    cache = TTLCache(ttl=100, max_size=2)

    cache.set("a", 1)
    cache.set("b", 2)
    clock.now += 101  # обе просрочены
    cache.set("c", 3)  # просроченные чистятся, а не вытесняются
    assert cache.get("c") == 3
    assert len(cache._store) == 1
