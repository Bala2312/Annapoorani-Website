import hashlib
import secrets
from collections import defaultdict, deque
from contextlib import nullcontext
from math import ceil
from time import monotonic
from typing import Protocol

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import CLOUDFLARE_WORKERS, RATE_LIMIT_BACKEND, REDIS_URL
from app.db.session import SessionLocal


def _new_lock():
    if CLOUDFLARE_WORKERS:
        return nullcontext()
    from threading import Lock

    return Lock()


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
        self._lock = _new_lock()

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

_redis_client = None
_redis_client_lock = _new_lock()


def _get_redis_client():
    global _redis_client
    from redis import Redis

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
    def __init__(self, limit: int, window_seconds: int, namespace: str, client=None):
        self.limit = limit
        self.window_seconds = window_seconds
        self.namespace = namespace
        self.client = client or _get_redis_client()

    def _key(self, identity: str) -> str:
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        return f"annapoorani:rate:{self.namespace}:{digest}"

    def check(self, key: str) -> int | None:
        from redis.exceptions import RedisError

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
        from redis.exceptions import RedisError

        try:
            return bool(self.client.ping())
        except RedisError as exc:
            raise RateLimitBackendUnavailable("Redis rate-limit backend is unavailable.") from exc


class PostgresTokenBucketLimiter:
    def __init__(self, limit: int, window_seconds: int, namespace: str):
        self.limit = limit
        self.window_seconds = window_seconds
        self.namespace = namespace

    def _key(self, identity: str) -> str:
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        return hashlib.sha256(f"{self.namespace}:{digest}".encode("utf-8")).hexdigest()

    def check(self, key: str) -> int | None:
        available = """
            LEAST(
                CAST(:limit AS double precision),
                GREATEST(
                    0.0,
                    rate_limit_buckets.tokens
                    + GREATEST(
                        0.0,
                        EXTRACT(EPOCH FROM (EXCLUDED.updated_at - rate_limit_buckets.updated_at))
                    ) * :refill_rate
                )
            )
        """
        statement = text(f"""
            INSERT INTO rate_limit_buckets (key_hash, tokens, updated_at, blocked_until)
            VALUES (:key_hash, GREATEST(0, :limit - 1), clock_timestamp(), NULL)
            ON CONFLICT (key_hash) DO UPDATE SET
                tokens = CASE
                    WHEN {available} >= 1.0 THEN ({available}) - 1.0
                    ELSE {available}
                END,
                updated_at = EXCLUDED.updated_at,
                blocked_until = CASE
                    WHEN {available} >= 1.0 THEN NULL
                    ELSE EXCLUDED.updated_at
                        + ((1.0 - ({available})) / :refill_rate) * INTERVAL '1 second'
                END
            RETURNING CASE
                WHEN blocked_until IS NULL THEN NULL
                ELSE GREATEST(
                    1,
                    CEIL(EXTRACT(EPOCH FROM (blocked_until - clock_timestamp())))::integer
                )
            END AS retry_after
        """)
        db = SessionLocal()
        try:
            retry_after = db.execute(
                statement,
                {
                    "key_hash": self._key(key),
                    "limit": self.limit,
                    "refill_rate": self.limit / self.window_seconds,
                },
            ).scalar_one()
            db.commit()
        except SQLAlchemyError as exc:
            db.rollback()
            raise RateLimitBackendUnavailable(
                "PostgreSQL rate-limit backend is unavailable."
            ) from exc
        finally:
            db.close()
        return int(retry_after) if retry_after is not None else None


def create_rate_limiter(limit: int, window_seconds: int, namespace: str) -> RateLimiter:
    if RATE_LIMIT_BACKEND == "redis":
        return RedisSlidingWindowLimiter(limit, window_seconds, namespace)
    if RATE_LIMIT_BACKEND == "postgres":
        return PostgresTokenBucketLimiter(limit, window_seconds, namespace)
    return SlidingWindowLimiter(limit, window_seconds)


def rate_limit_backend_status() -> tuple[str, str]:
    if RATE_LIMIT_BACKEND == "memory":
        return "memory", "connected"
    if RATE_LIMIT_BACKEND == "postgres":
        db = SessionLocal()
        try:
            available = db.execute(
                text("SELECT to_regclass('public.rate_limit_buckets') IS NOT NULL")
            ).scalar_one()
        except SQLAlchemyError:
            return "postgres", "unavailable"
        finally:
            db.close()
        return "postgres", "connected" if available else "unavailable"
    limiter = RedisSlidingWindowLimiter(1, 1, "readiness")
    try:
        limiter.ping()
    except RateLimitBackendUnavailable:
        return "redis", "unavailable"
    return "redis", "connected"
