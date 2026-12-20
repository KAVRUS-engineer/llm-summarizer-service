"""Простой потокобезопасный кеш в памяти с TTL и вытеснением LRU."""
import threading
import time
from collections import OrderedDict
from typing import Any


class TTLCache:
    def __init__(self, ttl: float = 300.0, max_size: int = 1000, enabled: bool = True) -> None:
        self.ttl = ttl
        self.max_size = max_size
        self.enabled = enabled
        # OrderedDict: порядок итерации = от наименее к наиболее недавно использованным.
        # move_to_end при hit даёт LRU-поведение вместо FIFO.
        self._store: OrderedDict[str, tuple[float, Any]] = OrderedDict()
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
                # Просроченную запись удаляем сразу: она больше никогда не будет валидной.
                del self._store[key]
                return None
            # Перезаписываем без изменения значения и TTL — только поднимаем запись
            # в конец порядка итерации (признак «недавно использована»).
            self._store.move_to_end(key)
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
                    # popitem(last=False) удаляет из начала порядка — наименее недавно
                    # использованную запись (LRU), а не первую вставленную (FIFO).
                    self._store.popitem(last=False)
            # Если ключ уже есть — обновляем значение и TTL, одновременно
            # отмечая запись как недавно использованную.
            self._store[key] = (time.monotonic() + self.ttl, value)
            self._store.move_to_end(key)
