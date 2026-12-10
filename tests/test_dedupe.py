"""core/dedupe.py 的規格測試。"""

from datetime import datetime, timezone


def test_dedupe_merges_canonical_url_keeps_earliest_and_sorts():
    """對應需求：「有關ai的相關一切」（多來源 → 同一件事只出現一次）。
    期望值：A（10:00Z）與 B（09:00Z，帶 utm_source）正規化後同網址，保留較早的 B；
    C（09:30Z）獨立保留；輸出依 published_at 由早到晚為 [B, C]。
    """
    from core.dedupe import dedupe
    from core.models import Item

    item_a = Item(
        source="rss:openai",
        url="https://openai.com/blog/x",
        title="Post A",
        published_at=datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc),
    )
    item_b = Item(
        source="hn",
        url="https://openai.com/blog/x/?utm_source=hn",
        title="Post B",
        published_at=datetime(2026, 12, 8, 9, 0, tzinfo=timezone.utc),
    )
    item_c = Item(
        source="rss:example",
        url="https://example.com/c",
        title="Post C",
        published_at=datetime(2026, 12, 8, 9, 30, tzinfo=timezone.utc),
    )

    result = dedupe([item_a, item_b, item_c])
    assert result == [item_b, item_c]


def test_dedupe_same_url_same_time_keeps_first_in_input_order():
    """對應需求：「有關ai的相關一切」（同網址同時間去重規則）。
    期望值：相同正規化網址且 published_at 相同時，保留輸入順序在前的那一則。
    """
    from core.dedupe import dedupe
    from core.models import Item

    same_time = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)
    first = Item(
        source="x",
        url="https://x.com/sama/status/1",
        title="First",
        published_at=same_time,
    )
    second = Item(
        source="x",
        url="https://twitter.com/sama/status/1?s=20",
        title="Second",
        published_at=same_time,
    )

    result = dedupe([first, second])
    assert result == [first]


def test_dedupe_empty_list():
    """對應需求：「有關ai的相關一切」（空輸入邊界）。
    期望值：空列表輸入回傳空列表 []。
    """
    from core.dedupe import dedupe

    assert dedupe([]) == []
