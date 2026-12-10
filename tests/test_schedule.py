"""第 5 輪 A1–A6：台灣每日 07:00 日報判斷。"""

from datetime import date, datetime

import pytest


def test_a1_before_daily_hour():
    """依據：規格第 5 輪 A1；手算：06:59:59 距 07:00 尚差 1 秒，回 None。"""
    from core.schedule import daily_due

    assert daily_due(datetime.fromisoformat("2026-12-09T06:59:59+08:00"), set()) is None


def test_a2_at_daily_hour():
    """依據：規格第 5 輪 A2；手算：07:00:00 已達門檻且今天未產，回 12 月 9 日。"""
    from core.schedule import daily_due

    assert daily_due(datetime.fromisoformat("2026-12-09T07:00:00+08:00"), set()) == date(2026, 12, 9)


def test_a3_already_generated_today():
    """依據：規格第 5 輪 A3；手算：雖達 07:00，12 月 9 日已在 existing，回 None。"""
    from core.schedule import daily_due

    assert daily_due(
        datetime.fromisoformat("2026-12-09T07:00:00+08:00"), {date(2026, 12, 9)}
    ) is None


def test_a4_utc_rolls_over_to_taipei_today():
    """依據：規格第 5 輪 A4；手算：UTC 12/8 23:30 加 8 小時為 12/9 07:30，回 12/9。"""
    from core.schedule import daily_due

    assert daily_due(
        datetime.fromisoformat("2026-12-08T23:30:00+00:00"), {date(2026, 12, 8)}
    ) == date(2026, 12, 9)


def test_a5_utc_before_taipei_daily_hour():
    """依據：規格第 5 輪 A5；手算：UTC 12/8 22:59 加 8 小時為 12/9 06:59，回 None。"""
    from core.schedule import daily_due

    assert daily_due(datetime.fromisoformat("2026-12-08T22:59:00+00:00"), set()) is None


def test_a6_naive_now_is_rejected():
    """依據：規格第 5 輪 A6；手算：12/9 08:00 未帶時區，無法換算台灣時間，拋 ValueError。"""
    from core.schedule import daily_due

    with pytest.raises(ValueError):
        daily_due(datetime(2026, 12, 9, 8), set())
