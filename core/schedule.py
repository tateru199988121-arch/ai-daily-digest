"""日報排程判定（純計算，僅用標準庫）。"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

DAILY_HOUR = 7
TAIPEI_TZ = ZoneInfo("Asia/Taipei")


def daily_due(now: datetime, existing: set[date]) -> date | None:
    """台灣時間 >= 07:00 且今天日報尚未產生時回傳今天日期，否則回傳 None。"""
    if now.utcoffset() is None:
        raise ValueError("now must include a timezone")
    taipei_now = now.astimezone(TAIPEI_TZ)
    today = taipei_now.date()
    if taipei_now.hour >= DAILY_HOUR and today not in existing:
        return today
    return None
