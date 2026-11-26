"""
Cost guard (tiêu chí 8).

Cộng dồn chi phí LLM (tính theo token) vào Redis theo ngày.
Tổng chi phí đạt hoặc vượt DAILY_BUDGET_USD → HTTP 402.
"""
import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from redis.exceptions import RedisError

from app.config import settings
from app.redis_client import get_redis

logger = logging.getLogger("agent.cost_guard")

# Giá USD / 1K tokens (tham khảo gpt-4o-mini)
PRICE_INPUT_PER_1K = 0.00015
PRICE_OUTPUT_PER_1K = 0.0006
COST_KEY_TTL_SECONDS = 48 * 3600


def _today_cost_key() -> str:
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return f"cost:daily:{day}"


def check_budget() -> None:
    """Gọi TRƯỚC khi gọi LLM. Hết budget → raise HTTPException(status_code=402)."""
    key = _today_cost_key()
    try:
        raw = get_redis().get(key)
    except (RedisError, OSError) as exc:
        logger.error("cost_guard_redis_error", extra={"error": str(exc)})
        raise HTTPException(status_code=503, detail="Cost guard storage unavailable") from exc

    spent = float(raw) if raw is not None else 0.0
    if spent >= settings.daily_budget_usd:
        raise HTTPException(
            status_code=402,
            detail="Daily LLM budget exceeded",
        )


def record_cost(input_tokens: int, output_tokens: int) -> float:
    """Gọi SAU khi gọi LLM. Cộng chi phí request vào Redis, trả về chi phí request."""
    request_cost = (
        (input_tokens / 1000.0) * PRICE_INPUT_PER_1K
        + (output_tokens / 1000.0) * PRICE_OUTPUT_PER_1K
    )
    key = _today_cost_key()
    try:
        client = get_redis()
        client.incrbyfloat(key, request_cost)
        client.expire(key, COST_KEY_TTL_SECONDS)
    except (RedisError, OSError) as exc:
        logger.error("cost_guard_record_error", extra={"error": str(exc)})
        raise HTTPException(status_code=503, detail="Cost guard storage unavailable") from exc

    return round(request_cost, 8)
