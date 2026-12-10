"""collect 的來源隔離、串接次序與結果契約測試。"""

from dataclasses import FrozenInstanceError, is_dataclass
from datetime import datetime, timezone

import pytest


def test_collect_preserves_order_counts_and_errors():
    """範例 8：s1 回 2、s2 boom、s3 回 1 → 3 則原序，counts=2/0/1，單一錯誤字串。"""
    from cli.collect import collect
    from core.models import Item

    since = datetime(2026, 12, 8, tzinfo=timezone.utc)
    first = Item("s1", "https://example.com/shared", "First", since)
    second = Item("s1", "https://example.com/second", "Second", since)
    third = Item("s3", "https://example.com/shared", "Third duplicate URL", since)
    calls = []

    class Source:
        def __init__(self, name, items, error=None):
            self.name = name
            self.items = items
            self.error = error

        def fetch(self, received_since):
            calls.append((self.name, received_since))
            if self.error is not None:
                raise self.error
            return self.items

    result = collect([
        Source("s1", [first, second]),
        Source("s2", [], RuntimeError("boom")),
        Source("s3", [third]),
    ], since)
    assert result.items == [first, second, third]
    assert result.counts == {"s1": 2, "s2": 0, "s3": 1}
    assert result.errors == {"s2": "RuntimeError: boom"}
    assert calls == [("s1", since), ("s2", since), ("s3", since)]


def test_collect_falls_back_to_class_name():
    """沒有 name 就用類別名稱；成功空來源算 0，失敗來源記 ValueError: invalid。"""
    from cli.collect import collect

    class EmptySource:
        def fetch(self, since):
            return []

    class BrokenSource:
        def fetch(self, since):
            raise ValueError("invalid")

    result = collect([EmptySource(), BrokenSource()], datetime(2026, 12, 8, tzinfo=timezone.utc))
    assert result.items == []
    assert result.counts == {"EmptySource": 0, "BrokenSource": 0}
    assert result.errors == {"BrokenSource": "ValueError: invalid"}


def test_collect_empty_input_and_frozen_result():
    """零個來源 → 三個空容器；CollectResult 是 frozen dataclass，重新指派欄位必須失敗。"""
    from cli.collect import CollectResult, collect

    result = collect([], datetime(2026, 12, 8, tzinfo=timezone.utc))
    assert isinstance(result, CollectResult)
    assert is_dataclass(result)
    assert (result.items, result.counts, result.errors) == ([], {}, {})
    with pytest.raises(FrozenInstanceError):
        result.items = []
