"""Простой потокобезопасный кеш в памяти с TTL."""
import threading
import time
from typing import Any


class TTLCache:
    def __init__(self, ttl: float = 300.0, max_size: int = 1000, enabled: bool = True) -> None:
        self.ttl = ttl
        self.max_size = max_size
        self.enabled = enabled
        self._store: dict = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> Any | None:
        if not self.enabled:
            return None
        with self._lock:
            item = self._store.get(key)
            if item is None:
                return None
            expires, value = item
            if time.monotonic() > expires:
                del self._store[key]
                return None
            return value

    def set(self, key: str, value: Any) -> None:
        if not self.enabled:
            return
        with self._lock:
            if len(self._store) >= self.max_size:
                now = time.monotonic()
                for k in [k for k, (exp, _) in self._store.items() if exp <= now]:
                    del self._store[k]
                if len(self._store) >= self.max_size:
                    self._store.pop(next(iter(self._store)))
            self._store[key] = (time.monotonic() + self.ttl, value)
