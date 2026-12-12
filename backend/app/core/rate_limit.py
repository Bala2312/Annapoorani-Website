import hashlib
import secrets
from collections import defaultdict, deque
from math import ceil
from threading import Lock
from time import monotonic
from typing import Protocol

from redis import Redis
from redis.exceptions import RedisError

from app.core.config import RATE_LIMIT_BACKEND, REDIS_URL


class RateLimiter(Protocol):
    limit: int

    def check(self, key: str) -> int | None: ...


class RateLimitBackendUnavailable(RuntimeError):
    pass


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


_SLIDING_WINDOW_SCRIPT = """
local key = KEYS[1]
local window_ms = tonumber(ARGV[1])
local limit = tonumber(ARGV[2])
local member = ARGV[3]
local redis_time = redis.call('TIME')
local now_ms = tonumber(redis_time[1]) * 1000 + math.floor(tonumber(redis_time[2]) / 1000)
redis.call('ZREMRANGEBYSCORE', key, '-inf', now_ms - window_ms)
local count = redis.call('ZCARD', key)
if count >= limit then
  local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
  if #oldest == 2 then
    local retry_after = math.max(1, math.ceil((tonumber(oldest[2]) + window_ms - now_ms) / 1000))
    return {0, retry_after}
  end
end
redis.call('ZADD', key, now_ms, member)
redis.call('PEXPIRE', key, window_ms)
return {1, 0}
"""

_redis_client: Redis | None = None
_redis_client_lock = Lock()


def _get_redis_client() -> Redis:
    global _redis_client
    with _redis_client_lock:
        if _redis_client is None:
            _redis_client = Redis.from_url(
                REDIS_URL,
                decode_responses=True,
                socket_connect_timeout=1,
                socket_timeout=1,
                retry_on_timeout=False,
            )
        return _redis_client


class RedisSlidingWindowLimiter:
    def __init__(self, limit: int, window_seconds: int, namespace: str, client: Redis | None = None):
        self.limit = limit
        self.window_seconds = window_seconds
        self.namespace = namespace
        self.client = client or _get_redis_client()

    def _key(self, identity: str) -> str:
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        return f"annapoorani:rate:{self.namespace}:{digest}"

    def check(self, key: str) -> int | None:
        try:
            allowed, retry_after = self.client.eval(
                _SLIDING_WINDOW_SCRIPT,
                1,
                self._key(key),
                self.window_seconds * 1000,
                self.limit,
                secrets.token_urlsafe(16),
            )
        except RedisError as exc:
            raise RateLimitBackendUnavailable("Redis rate-limit backend is unavailable.") from exc
        return None if int(allowed) == 1 else max(1, int(retry_after))

    def ping(self) -> bool:
        try:
            return bool(self.client.ping())
        except RedisError as exc:
            raise RateLimitBackendUnavailable("Redis rate-limit backend is unavailable.") from exc


def create_rate_limiter(limit: int, window_seconds: int, namespace: str) -> RateLimiter:
    if RATE_LIMIT_BACKEND == "redis":
        return RedisSlidingWindowLimiter(limit, window_seconds, namespace)
    return SlidingWindowLimiter(limit, window_seconds)


def rate_limit_backend_status() -> tuple[str, str]:
    if RATE_LIMIT_BACKEND == "memory":
        return "memory", "connected"
    limiter = RedisSlidingWindowLimiter(1, 1, "readiness")
    try:
        limiter.ping()
    except RateLimitBackendUnavailable:
        return "redis", "unavailable"
    return "redis", "connected"
