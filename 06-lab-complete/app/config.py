"""
Config — 12-Factor: mọi cấu hình đọc từ biến môi trường.
"""
import os
from dataclasses import dataclass, field


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return int(raw)


def _get_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


def _get_budget_usd() -> float:
    daily_raw = os.getenv("DAILY_BUDGET_USD")
    if daily_raw is not None and daily_raw.strip() != "":
        return float(daily_raw)
    monthly_raw = os.getenv("MONTHLY_BUDGET_USD")
    if monthly_raw is not None and monthly_raw.strip() != "":
        return float(monthly_raw)
    return 1.0


@dataclass
class Settings:
    port: int = field(default_factory=lambda: _get_int("PORT", 8000))
    environment: str = field(default_factory=lambda: os.getenv("ENVIRONMENT", "development"))
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO").upper())
    agent_api_key: str = field(default_factory=lambda: os.getenv("AGENT_API_KEY", ""))
    redis_url: str = field(
        default_factory=lambda: os.getenv("REDIS_URL", "redis://localhost:6379/0")
    )
    rate_limit_per_minute: int = field(
        default_factory=lambda: _get_int("RATE_LIMIT_PER_MINUTE", 10)
    )
    daily_budget_usd: float = field(default_factory=_get_budget_usd)


settings = Settings()
