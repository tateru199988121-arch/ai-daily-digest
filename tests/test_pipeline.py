"""cli/digest.py 的端對端流程規格測試。"""

from datetime import date, datetime, timezone


class _FakeSource:
    def __init__(self, items):
        self._items = items
        self.received_since = []

    def fetch(self, since: datetime):
        self.received_since.append(since)
        return list(self._items)


def test_build_digest_dedupes_and_filters_time_window():
    """對應需求：「那有最新消息後 早上或是固定時間就可以整理成日報」「有關ai的相關一切」。
    期望值：issue_date=2026-12-09（時間窗 [2026-12-07T23:00Z, 2026-12-08T23:00Z)）：
    來源 1 有 A（10:00Z）與窗外 B（12-07T20:00Z）；來源 2 有 A 的重複（twitter.com?s=20，11:00Z）與 C（12:00Z）。
    去重留較早的 A、濾掉窗外 B → 輸出含 A 網址恰好 1 次、不含 twitter 重複網址、含 C 網址、不含 B 網址，
    且各來源收到 since=2026-12-07T23:00Z。
    """
    from cli.digest import build_digest
    from core.models import DigestEntry, Item

    class _SimpleSummarizer:
        def summarize(self, item: Item) -> DigestEntry:
            return DigestEntry(
                title=item.title,
                summary=f"摘要：{item.title}",
                url=item.url,
                category="產業",
                score=item.engagement,
            )

        def extract_keywords(self, item: Item) -> list[str]:
            return []

        def pick_learning(self, entries: list[DigestEntry]) -> DigestEntry | None:
            return None

    item_a = Item(
        source="x",
        url="https://x.com/a/status/1",
        title="Item A",
        published_at=datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc),
        engagement=10,
    )
    item_b_old = Item(
        source="rss:example",
        url="https://example.com/old",
        title="Item B Old",
        published_at=datetime(2026, 12, 7, 20, 0, tzinfo=timezone.utc),
        engagement=99,
    )
    item_a_dup = Item(
        source="x",
        url="https://twitter.com/a/status/1?s=20",
        title="Item A Duplicate",
        published_at=datetime(2026, 12, 8, 11, 0, tzinfo=timezone.utc),
        engagement=20,
    )
    item_c = Item(
        source="rss:example",
        url="https://example.com/c",
        title="Item C",
        published_at=datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc),
        engagement=5,
    )

    src1 = _FakeSource([item_a, item_b_old])
    src2 = _FakeSource([item_a_dup, item_c])

    md = build_digest(
        issue_date=date(2026, 12, 9),
        sources=[src1, src2],
        summarizer=_SimpleSummarizer(),
        prev7_keywords={},
    )

    expected_since = datetime(2026, 12, 7, 23, 0, tzinfo=timezone.utc)
    assert src1.received_since == [expected_since]
    assert src2.received_since == [expected_since]

    assert md.count("https://x.com/a/status/1") == 1
    assert "https://twitter.com/a/status/1?s=20" not in md
    assert "https://example.com/c" in md
    assert "https://example.com/old" not in md


def test_build_digest_integrates_rising_keywords_and_empty_sources():
    """對應需求：「抓到最近關鍵字的東西」「有什麼可以學習的東西」（流程整合與空來源邊界）。
    期望值：3 則窗內貼文皆抽到 "GPT-6"（today=3, prev7=0 → 上升）時，日報包含 "GPT-6" 與學習推薦；
    當來源皆回傳空陣列時，產出含日期標題與兩個空狀態提示的日報。
    """
    from cli.digest import build_digest
    from core.models import DigestEntry, Item

    class _KeywordSummarizer:
        def summarize(self, item: Item) -> DigestEntry:
            return DigestEntry(
                title=item.title,
                summary=item.title,
                url=item.url,
                category="新模型",
                score=item.engagement,
            )

        def extract_keywords(self, item: Item) -> list[str]:
            return ["GPT-6"]

        def pick_learning(self, entries: list[DigestEntry]) -> DigestEntry | None:
            return entries[0] if entries else None

    items = [
        Item(
            source="x",
            url=f"https://example.com/post-{i}",
            title=f"Post {i}",
            published_at=datetime(2026, 12, 8, 10 + i, 0, tzinfo=timezone.utc),
            engagement=10 - i,
        )
        for i in range(3)
    ]

    md = build_digest(
        issue_date=date(2026, 12, 9),
        sources=[_FakeSource(items)],
        summarizer=_KeywordSummarizer(),
        prev7_keywords={},
    )
    assert "GPT-6" in md[md.index("## 📈 今日關鍵字") : md.index("## 🎓 今天可以學什麼")]
    assert "https://example.com/post-0" in md[md.index("## 🎓 今天可以學什麼") :]

    md_empty = build_digest(
        issue_date=date(2026, 12, 9),
        sources=[_FakeSource([])],
        summarizer=_KeywordSummarizer(),
        prev7_keywords={},
    )
    assert "# AI 每日日報 2026-12-09" in md_empty
    assert "（今天沒有明顯上升的關鍵字）" in md_empty
    assert "（今天沒有推薦）" in md_empty
