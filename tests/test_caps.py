from datetime import datetime, timezone

from core.caps import cap_per_source
from core.models import Item


def item(source, number, engagement):
    return Item(source, f"https://example.com/{number}", str(number),
                datetime(2026, 12, 8, tzinfo=timezone.utc), engagement=engagement)


def test_cap_spec_example_preserves_interleaved_order():
    """B：HF 分數 5、9、1、9、3，前二是第 2、4；HN 未設限全留，交錯順序不變。"""
    items = [item("hf_papers", 1, 5), item("hn", "h1", 0),
             item("hf_papers", 2, 9), item("hf_papers", 3, 1),
             item("hn", "h2", 0), item("hf_papers", 4, 9), item("hf_papers", 5, 3)]
    assert cap_per_source(items, {"hf_papers": 2}) == [items[1], items[2], items[4], items[5]]
    assert [row.title for row in items] == ["1", "h1", "2", "3", "h2", "4", "5"]


def test_cap_tie_boundary_zero_and_unlisted():
    """三則同分取輸入前二；零上限全移除該來源，未列來源不受影響。"""
    items = [item("hf_papers", i, 9) for i in range(3)] + [item("hn", "h", 1)]
    assert cap_per_source(items, {"hf_papers": 2}) == items[:2] + items[3:]
    assert cap_per_source(items, {"hf_papers": 0}) == items[3:]
    assert cap_per_source(items, {}) == items
    assert cap_per_source(items, {"hf_papers": 10, "absent": 1}) == items
    assert cap_per_source([], {"hf_papers": 2}) == []
