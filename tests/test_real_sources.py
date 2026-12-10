"""僅用 -m real 明確選取時才執行的真實來源驗收。"""

from datetime import datetime, timedelta, timezone

import pytest


@pytest.mark.real
def test_real_sources_at_least_ten_fetch_without_errors():
    """範例 11：12 個來源各抓現在減 7 天；成功指 fetch 無例外，至少 10 個，不要求非空。"""
    from sources.http import get_json, get_text
    from sources.registry import build_sources

    sources = build_sources(get_text, get_json)
    assert len(sources) == 12
    since = datetime.now(timezone.utc) - timedelta(days=7)
    successes = []
    errors = {}
    for source in sources:
        try:
            source.fetch(since)
        except Exception as exc:
            errors[source.name] = f"{type(exc).__name__}: {exc}"
        else:
            successes.append(source.name)
    assert len(successes) >= 10, f"成功 {len(successes)}/12；錯誤：{errors}"
