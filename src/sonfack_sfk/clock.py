"""Horloge Koweït (UTC+3) pour les resets quotidiens."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sonfack_sfk.config import KUWAIT_TZ

KUWAIT = ZoneInfo(KUWAIT_TZ)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_kuwait() -> datetime:
    return datetime.now(KUWAIT)


def kuwait_day_key(dt: datetime | None = None) -> str:
    current = dt.astimezone(KUWAIT) if dt else now_kuwait()
    return current.strftime("%Y-%m-%d")


def next_kuwait_midnight(dt: datetime | None = None) -> datetime:
    current = dt.astimezone(KUWAIT) if dt else now_kuwait()
    nxt = (current + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return nxt


def ms_until_kuwait_midnight(now_ms: int) -> int:
    current = datetime.fromtimestamp(now_ms / 1000.0, tz=KUWAIT)
    nxt = next_kuwait_midnight(current)
    return int((nxt - current).total_seconds() * 1000)
