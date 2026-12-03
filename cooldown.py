import threading
import time


class CooldownCache:
    def __init__(self, seconds: int):
        self._cache: dict[str, float] = {}
        self._lock = threading.Lock()
        self._seconds = seconds

    def check_and_set(self, key: str) -> bool:
        """Returns True and records timestamp if the cooldown has elapsed."""
        now = time.time()
        with self._lock:
            if now - self._cache.get(key, 0) > self._seconds:
                self._cache[key] = now
                if len(self._cache) > 1000:
                    # Chave vencida = mesmo efeito de não existir: poda.
                    self._cache = {k: t for k, t in self._cache.items() if now - t <= self._seconds}
                return True
        return False
