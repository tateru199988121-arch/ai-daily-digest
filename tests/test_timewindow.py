"""core/timewindow.py 的規格測試。"""

from datetime import date, datetime, timedelta, timezone

import pytest


def test_digest_window_taipei_default():
    """對應需求：「可以聽到昨天或是台灣時間凌晨時有什麼最新消息」「早上或是固定時間就可以整理成日報」。
    期望值：2026-12-09 台灣 07:00 出刊涵蓋台灣 2026-12-08 07:00 至 2026-12-09 07:00，
    換算 UTC（UTC+8 減 8 小時）為 (2026-12-07T23:00Z, 2026-12-08T23:00Z)。
    """
    from core.timewindow import digest_window

    start, end = digest_window(date(2026, 12, 9))
    expected_start = datetime(2026, 12, 7, 23, 0, tzinfo=timezone.utc)
    expected_end = datetime(2026, 12, 8, 23, 0, tzinfo=timezone.utc)

    assert (start, end) == (expected_start, expected_end)
    assert start.utcoffset() == timedelta(0)
    assert end.utcoffset() == timedelta(0)


def test_digest_window_month_boundary_and_custom_hour():
    """對應需求：「早上或是固定時間就可以整理成日報」（跨月與自訂出刊小時邊界）。
    期望值：2026-12-01 台灣 07:00 → 台灣 11-30 07:00 到 12-01 07:00 → UTC (2026-11-29T23:00Z, 2026-11-30T23:00Z)；
    2026-12-09 台灣 08:00 → UTC (2026-12-08T00:00Z, 2026-12-09T00:00Z)。
    """
    from core.timewindow import digest_window

    assert digest_window(date(2026, 12, 1)) == (
        datetime(2026, 11, 29, 23, 0, tzinfo=timezone.utc),
        datetime(2026, 11, 30, 23, 0, tzinfo=timezone.utc),
    )
    assert digest_window(date(2026, 12, 9), tz="Asia/Taipei", hour=8) == (
        datetime(2026, 12, 8, 0, 0, tzinfo=timezone.utc),
        datetime(2026, 12, 9, 0, 0, tzinfo=timezone.utc),
    )


@pytest.mark.parametrize(
    ("dt", "expected"),
    [
        (datetime(2026, 12, 7, 23, 0, 0, tzinfo=timezone.utc), True),
        (datetime(2026, 12, 8, 22, 59, 59, tzinfo=timezone.utc), True),
        (datetime(2026, 12, 8, 23, 0, 0, tzinfo=timezone.utc), False),
        (datetime(2026, 12, 7, 22, 59, 59, tzinfo=timezone.utc), False),
    ],
)
def test_in_window_half_open_boundaries(dt, expected):
    """對應需求：「可以聽到昨天或是台灣時間凌晨時有什麼最新消息」（半開區間 [start, end)）。
    期望值：對 2026-12-09 期 [2026-12-07T23:00Z, 2026-12-08T23:00Z)：
    start 整點 True、end 前一秒 True、end 整點 False（歸下一期）、start 前一秒 False。
    """
    from core.timewindow import digest_window, in_window

    window = digest_window(date(2026, 12, 9))
    assert in_window(dt, window) is expected


def test_in_window_non_utc_aware_datetime():
    """對應需求：「早上或是固定時間就可以整理成日報」（不同時區表示同一時間點）。
    期望值：2026-12-09T06:59:59+08:00 等於 2026-12-08T22:59:59Z → True；
    2026-12-09T07:00:00+08:00 等於 2026-12-08T23:00:00Z → False。
    """
    from core.timewindow import digest_window, in_window

    tz_taipei = timezone(timedelta(hours=8))
    window = digest_window(date(2026, 12, 9))
    assert in_window(datetime(2026, 12, 9, 6, 59, 59, tzinfo=tz_taipei), window) is True
    assert in_window(datetime(2026, 12, 9, 7, 0, 0, tzinfo=tz_taipei), window) is False


def test_in_window_naive_datetime_raises_value_error():
    """對應需求：「沒有時區的時間一律拒收」。
    期望值：傳入沒有時區的 datetime 給 in_window 必須拋出 ValueError。
    """
    from core.timewindow import digest_window, in_window

    window = digest_window(date(2026, 12, 9))
    with pytest.raises(ValueError):
        in_window(datetime(2026, 12, 8, 12, 0, 0), window)


def test_parse_time_iso_and_rfc2822_equivalence():
    """對應需求：「可以聽到昨天或是台灣時間凌晨時有什麼最新消息」（解析多來源時間格式）。
    期望值：ISO Z、ISO -08:00（10:00 + 8 小時 = 18:00Z）與 RFC 2822 GMT 三者相等，皆為 2026-12-08T18:00Z。
    """
    from core.timewindow import parse_time

    expected = datetime(2026, 12, 8, 18, 0, tzinfo=timezone.utc)
    t_z = parse_time("2026-12-08T18:00:00Z")
    t_offset = parse_time("2026-12-08T10:00:00-08:00")
    t_rfc = parse_time("Tue, 08 Dec 2026 18:00:00 GMT")

    assert t_z == expected
    assert t_offset == expected
    assert t_rfc == expected
    assert t_z == t_offset == t_rfc
    assert t_z.tzinfo is not None
    assert t_offset.tzinfo is not None
    assert t_rfc.tzinfo is not None


def test_parse_time_naive_raises_value_error():
    """對應需求：「沒有時區的時間一律拒收」。
    期望值：沒有時區的 ISO 字串 "2026-12-08T18:00:00" 必須拋出 ValueError。
    """
    from core.timewindow import parse_time

    with pytest.raises(ValueError):
        parse_time("2026-12-08T18:00:00")
