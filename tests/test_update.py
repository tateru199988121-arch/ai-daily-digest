"""第 5 輪 D1–D4：注入呼叫以驗證排程流程。"""

from datetime import date, datetime

import pytest


@pytest.fixture
def output_dir(tmp_path):
    output = tmp_path / "output"
    output.mkdir()
    return output


def record_functions(calls, feed_error=None):
    def feed_fn(now):
        calls.append(("feed", now))
        if feed_error is not None:
            raise feed_error

    def digest_fn(issue_date):
        calls.append(("digest", issue_date))

    def build_fn():
        calls.append(("build",))

    return {"feed_fn": feed_fn, "digest_fn": digest_fn, "build_fn": build_fn}


def test_d1_update_orders_feed_daily_digest_and_build(output_dir):
    """依據：規格第 5 輪 D1；手算：12/8 非今天、notes 非日期，12/9 07:30 已到期，依序 feed、digest(12/9)、build，回 0。"""
    from cli.update import run_update

    (output_dir / "2026-12-08.json").write_text("{}", encoding="utf-8")
    (output_dir / "notes.json").write_text("{}", encoding="utf-8")
    now = datetime.fromisoformat("2026-12-09T07:30:00+08:00")
    calls = []

    assert run_update(now, output_dir, **record_functions(calls)) == 0
    assert calls == [("feed", now), ("digest", date(2026, 12, 9)), ("build",)]


def test_d2_existing_today_skips_digest(output_dir):
    """依據：規格第 5 輪 D2；手算：12/9.json 已存在，07:30 也不重產，只呼叫 feed、build，無錯回 0。"""
    from cli.update import run_update

    (output_dir / "2026-12-09.json").write_text(
        '{"date":"2026-12-09","entries":[]}', encoding="utf-8"
    )
    now = datetime.fromisoformat("2026-12-09T07:30:00+08:00")
    calls = []

    assert run_update(now, output_dir, **record_functions(calls)) == 0
    assert calls == [("feed", now), ("build",)]


def test_d3_feed_error_still_runs_digest_and_build(output_dir, capsys):
    """依據：規格第 5 輪 D3；手算：feed 失敗計錯，但 07:30 仍到期，接著 digest(12/9)、build，總回傳 1。"""
    from cli.update import run_update

    now = datetime.fromisoformat("2026-12-09T07:30:00+08:00")
    calls = []

    assert run_update(
        now, output_dir,
        **record_functions(calls, feed_error=RuntimeError("快訊更新失敗")),
    ) == 1

    assert calls == [("feed", now), ("digest", date(2026, 12, 9)), ("build",)]
    captured = capsys.readouterr()
    assert "快訊更新失敗" in captured.out + captured.err


def test_d4_before_daily_hour_skips_digest(output_dir):
    """依據：規格第 5 輪 D4；手算：12/9 06:30 距 07:00 尚差 30 分鐘，只呼叫 feed、build，無錯回 0。"""
    from cli.update import run_update

    now = datetime.fromisoformat("2026-12-09T06:30:00+08:00")
    calls = []

    assert run_update(now, output_dir, **record_functions(calls)) == 0
    assert calls == [("feed", now), ("build",)]
