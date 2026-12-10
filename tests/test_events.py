"""core/events.py 的規格範例與邊界測試（對應 docs/介面規格-第4輪.md 範例 1～3）。"""

from datetime import datetime, timezone

import pytest

from core.events import event_links, group_events, pick_representative, source_priority
from core.models import Item


def test_event_links_spec_example_1():
    """對應規格範例 1：
    raw 有 4 筆：id=1→0 合法（都在 [0,5) 且不等）；id=2→2 指向自己略過；
    id=3→9 超出範圍 n=5 略過；id=4→"0" 非整數略過 → 期望值 {1: 0}。
    """
    raw = {
        "items": [
            {"id": 1, "same_event_as": 0},
            {"id": 2, "same_event_as": 2},
            {"id": 3, "same_event_as": 9},
            {"id": 4, "same_event_as": "0"},
        ]
    }
    assert event_links(raw, 5) == {1: 0}


def test_event_links_rejects_bool_negative_duplicates_and_malformed():
    """推導：布林(True/False)、負數、浮點、重複 id 的後續覆寫、非 dict 輸入皆應忽略。"""
    raw = {
        "items": [
            {"id": True, "same_event_as": 0},
            {"id": 1, "same_event_as": False},
            {"id": 2, "same_event_as": -1},
            {"id": 3, "same_event_as": 1.0},
            {"id": 0, "same_event_as": None},
            {"id": 0, "same_event_as": 2},
            "not-a-dict",
        ]
    }
    assert event_links(raw, 5) == {}
    assert event_links({}, 5) == {}
    assert event_links({"items": None}, 5) == {}
    assert event_links({"items": [{"id": 1, "same_event_as": 0}]}, 0) == {}


def test_group_events_spec_example_2():
    """對應規格範例 2：
    1. n=5, links={1:0, 3:1}：1-0 與 3-1 聯集得 {0,1,3}，2 與 4 獨立；
       各組內由小到大、組間依最小索引排序 → [[0, 1, 3], [2], [4]]。
    2. n=3, links={}：全部獨立 → [[0], [1], [2]]。
    """
    assert group_events(5, {1: 0, 3: 1}) == [[0, 1, 3], [2], [4]]
    assert group_events(3, {}) == [[0], [1], [2]]


def test_group_events_undirected_and_empty():
    """推導：links 視為無向邊，{0: 2, 3: 2} 聯集得 [0, 2, 3]，1 獨立；n=0 回傳 []。"""
    assert group_events(4, {0: 2, 3: 2}) == [[0, 2, 3], [1]]
    assert group_events(0, {}) == []


def test_source_priority_levels():
    """推導：7 個官方部落格為 0；其他 rss:* 與 x 為 1；hn、hf_papers 與其他為 2。"""
    for official in (
        "rss:openai",
        "rss:deepmind",
        "rss:google_ai",
        "rss:microsoft_ai",
        "rss:nvidia",
        "rss:huggingface",
        "rss:mistral",
    ):
        assert source_priority(official) == 0

    for mid in ("rss:techcrunch_ai", "rss:theverge_ai", "rss:ithome_ai", "x"):
        assert source_priority(mid) == 1

    for low in ("hn", "hf_papers", "other", ""):
        assert source_priority(low) == 2


def test_pick_representative_spec_example_3():
    """對應規格範例 3：
    1. [techcrunch(1, 16:00Z), google(0, 15:00Z), deepmind(0, 14:20Z), hn(2, 13:00Z)]：
       官方 0 級有 google(1) 與 deepmind(2)，deepmind 14:20Z 早於 google 15:00Z → 期望值 2。
    2. 全部同級同時間 → 取索引最小 → 期望值 0。
    """
    items = [
        Item(
            "rss:techcrunch_ai",
            "https://techcrunch.com/nb3",
            "TC",
            datetime(2026, 12, 8, 16, 0, tzinfo=timezone.utc),
        ),
        Item(
            "rss:google_ai",
            "https://blog.google/nb3",
            "Google",
            datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc),
        ),
        Item(
            "rss:deepmind",
            "https://deepmind.google/nb3",
            "DeepMind",
            datetime(2026, 12, 8, 14, 20, tzinfo=timezone.utc),
        ),
        Item(
            "hn",
            "https://news.ycombinator.com/item?id=1",
            "HN",
            datetime(2026, 12, 8, 13, 0, tzinfo=timezone.utc),
        ),
    ]
    assert pick_representative(items) == 2

    same_dt = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
    tied = [
        Item("rss:techcrunch_ai", "https://example.com/0", "A", same_dt),
        Item("rss:theverge_ai", "https://example.com/1", "B", same_dt),
        Item("x", "https://x.com/2", "C", same_dt),
    ]
    assert pick_representative(tied) == 0


def test_pick_representative_empty_raises():
    with pytest.raises(ValueError):
        pick_representative([])
