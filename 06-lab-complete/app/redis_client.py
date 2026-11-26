"""
Kết nối Redis dùng chung cho rate limiter và cost guard.

App vẫn khởi động được khi Redis chưa sẵn sàng (không ping lúc import).
"""
import logging
import redis
from redis.exceptions import RedisError

from app.config import settings

logger = logging.getLogger("agent.redis")

_REDIS_TIMEOUT_SECONDS = 1.5

r: redis.Redis | None = None


def get_redis() -> redis.Redis:
    """Trả về Redis client (khởi tạo lazy, không kết nối lúc import)."""
    global r
    if r is None:
        if not settings.redis_url:
            raise RedisError("REDIS_URL is not configured")
        r = redis.from_url(
            settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=_REDIS_TIMEOUT_SECONDS,
            socket_timeout=_REDIS_TIMEOUT_SECONDS,
        )
    return r


def redis_healthy() -> bool:
    """Kiểm tra kết nối Redis cho endpoint GET /ready."""
    try:
        return bool(get_redis().ping())
    except (RedisError, ValueError, OSError) as exc:
        logger.warning("redis_healthcheck_failed", extra={"error": str(exc)})
        return False


def close_redis() -> None:
    """Đóng connection pool Redis khi ứng dụng tắt."""
    global r
    if r is not None:
        try:
            r.close()
        except Exception as exc:
            logger.warning("redis_close_failed", extra={"error": str(exc)})
        finally:
            r = None
