"""core/models.py 的規格測試。"""

from dataclasses import FrozenInstanceError
from datetime import datetime, timezone

import pytest


def test_item_normal_and_defaults():
    """對應需求：「希望是可以公開給其他人用」「有什麼消息」。
    期望值：帶 UTC 時區的 Item 可正常建立，選填欄位預設 author=""、text_excerpt=""、engagement=0，且為不可變 dataclass。
    """
    from core.models import Item

    dt = datetime(2026, 12, 8, 18, 0, tzinfo=timezone.utc)
    item = Item(
        source="x",
        url="https://x.com/openai/status/1",
        title="GPT-6 preview",
        published_at=dt,
    )

    assert item.source == "x"
    assert item.url == "https://x.com/openai/status/1"
    assert item.title == "GPT-6 preview"
    assert item.published_at == dt
    assert item.author == ""
    assert item.text_excerpt == ""
    assert item.engagement == 0

    with pytest.raises(FrozenInstanceError):
        item.title = "changed"


def test_item_naive_published_at_raises_value_error():
    """對應需求：「可以聽到昨天或是台灣時間凌晨時有什麼最新消息」（所有時間必須帶時區）。
    期望值：published_at 沒有時區（tzinfo=None）時，建構 Item 必須拋出 ValueError。
    """
    from core.models import Item

    naive_dt = datetime(2026, 12, 8, 18, 0, 0)
    with pytest.raises(ValueError):
        Item(
            source="rss:openai",
            url="https://openai.com/blog/gpt-6",
            title="GPT-6",
            published_at=naive_dt,
        )


def test_item_text_excerpt_truncated_to_280():
    """對應需求：「希望是可以公開給其他人用」（版權：摘錄最多 280 字）。
    期望值：text_excerpt="a"*500 截斷為長度 280；"x"*280 + "y"*220 只保留前 280 個 "x"。
    """
    from core.models import Item

    dt = datetime(2026, 12, 8, 18, 0, tzinfo=timezone.utc)
    item_a = Item(
        source="x",
        url="https://x.com/openai/status/2",
        title="Long post",
        published_at=dt,
        text_excerpt="a" * 500,
    )
    assert len(item_a.text_excerpt) == 280
    assert item_a.text_excerpt == "a" * 280

    item_xy = Item(
        source="x",
        url="https://x.com/openai/status/3",
        title="Long post prefix",
        published_at=dt,
        text_excerpt=("x" * 280) + ("y" * 220),
    )
    assert len(item_xy.text_excerpt) == 280
    assert item_xy.text_excerpt == "x" * 280


def test_item_text_excerpt_exact_280_unchanged():
    """對應需求：「希望是可以公開給其他人用」（版權：摘錄最多 280 字邊界）。
    期望值：剛好 280 字的 text_excerpt 完整保留，長度為 280。
    """
    from core.models import Item

    dt = datetime(2026, 12, 8, 18, 0, tzinfo=timezone.utc)
    exact_text = "b" * 280
    item = Item(
        source="x",
        url="https://x.com/openai/status/4",
        title="Exact 280",
        published_at=dt,
        text_excerpt=exact_text,
    )
    assert len(item.text_excerpt) == 280
    assert item.text_excerpt == exact_text


def test_parse_result_and_digest_entry_fields():
    """對應需求：「整理成日報」「欄位缺漏的單則略過並計數」。
    期望值：ParseResult 與 DigestEntry 為不可變 dataclass，欄位與規格一致。
    """
    from core.models import DigestEntry, Item, ParseResult

    dt = datetime(2026, 12, 8, 18, 0, tzinfo=timezone.utc)
    item = Item(
        source="hn",
        url="https://example.com/ai",
        title="AI News",
        published_at=dt,
        author="alice",
        text_excerpt="summary",
        engagement=42,
    )
    parsed = ParseResult(items=[item], skipped=1)
    assert parsed.items == [item]
    assert parsed.skipped == 1

    entry = DigestEntry(
        title="AI News",
        summary="重點摘要",
        url="https://example.com/ai",
        category="產業",
        score=8,
    )
    assert entry.title == "AI News"
    assert entry.summary == "重點摘要"
    assert entry.url == "https://example.com/ai"
    assert entry.category == "產業"
    assert entry.score == 8

    with pytest.raises(FrozenInstanceError):
        entry.score = 10
