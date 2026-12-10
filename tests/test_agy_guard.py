from datetime import datetime, timezone

import pytest

from core.models import Item
from llm.agy import AgySummarizer


def test_default_agy_run_is_blocked_globally():
    """未注入 run 的一則消息必須由全域保護擋下，不得啟動真正的 agy。"""
    item = Item(
        "hn", "https://example.com/guard", "AI headline",
        datetime(2026, 12, 8, tzinfo=timezone.utc),
    )
    with pytest.raises(RuntimeError, match="^測試不准呼叫真的 agy$"):
        AgySummarizer().analyze([item])
