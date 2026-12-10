from collections import defaultdict, deque
from math import ceil
from threading import Lock
from time import monotonic


class SlidingWindowLimiter:
    def __init__(self, limit: int, window_seconds: int):
        self.limit = limit
        self.window_seconds = window_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str) -> int | None:
        now = monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            events = self._events[key]
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= self.limit:
                return max(1, ceil(self.window_seconds - (now - events[0])))
            events.append(now)
            if len(self._events) > 10_000:
                for stale_key in [name for name, values in self._events.items() if not values or values[-1] <= cutoff]:
                    self._events.pop(stale_key, None)
            return None

    def clear(self) -> None:
        with self._lock:
            self._events.clear()
