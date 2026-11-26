"""
Rate limiting (tiêu chí 7).

Sliding window 60 giây lưu trong Redis Sorted Set, đảm bảo đồng bộ
giữa các worker/instance và giữ trạng thái sau khi restart agent.
"""
import hashlib
import logging
import time
import uuid

from fastapi import HTTPException
from redis.exceptions import RedisError

from app.config import settings
from app.redis_client import get_redis

logger = logging.getLogger("agent.rate_limiter")

WINDOW_SECONDS = 60

_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]

redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
local current = redis.call('ZCARD', key)
if current >= limit then
    return 0
end
redis.call('ZADD', key, now, member)
redis.call('EXPIRE', key, window)
return 1
"""


def _rate_limit_key(api_key: str) -> str:
    digest = hashlib.sha256(api_key.encode("utf-8")).hexdigest()[:16]
    return f"ratelimit:{digest}"


def check_rate_limit(key: str) -> None:
    """Kiểm tra giới hạn request/phút trên Redis; vượt → HTTP 429."""
    now = time.time()
    member = f"{now}:{uuid.uuid4().hex}"
    redis_key = _rate_limit_key(key)
    limit = settings.rate_limit_per_minute

    try:
        client = get_redis()
        allowed = client.eval(
            _SLIDING_WINDOW_LUA,
            1,
            redis_key,
            str(now),
            str(WINDOW_SECONDS),
            str(limit),
            member,
        )
    except (RedisError, OSError) as exc:
        logger.error("rate_limit_redis_error", extra={"error": str(exc)})
        raise HTTPException(status_code=503, detail="Rate limiter storage unavailable") from exc

    if int(allowed) == 0:
        raise HTTPException(
            status_code=429,
            detail="Rate limit exceeded",
            headers={"Retry-After": str(WINDOW_SECONDS)},
        )
