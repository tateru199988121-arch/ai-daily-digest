"""sources/rss.py 的規格測試。"""

from datetime import datetime, timezone
from pathlib import Path

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "rss_sample.xml"


def test_parse_feed_fixture():
    """對應需求：「其他的網站就用其他方式去找資料」。
    期望值：RSS 2.0 fixture 有 3 個 item，其中 1 個缺少 pubDate → 結果 2 則、skipped=1；
    第一則 pubDate "Tue, 08 Dec 2026 18:00:00 GMT" → 2026-12-08T18:00Z；
    第二則 pubDate "Tue, 08 Dec 2026 10:30:00 -0800"（+8 小時）→ 2026-12-08T18:30Z。
    """
    xml_text = FIXTURE_PATH.read_text(encoding="utf-8")

    from sources.rss import parse_feed

    result = parse_feed(xml_text, source="rss:openai")
    assert len(result.items) == 2
    assert result.skipped == 1

    first, second = result.items
    assert first.source == "rss:openai"
    assert first.title == "OpenAI Releases GPT-6"
    assert first.url == "https://openai.com/blog/gpt-6"
    assert first.published_at == datetime(2026, 12, 8, 18, 0, tzinfo=timezone.utc)

    assert second.source == "rss:openai"
    assert second.title == "Reasoning API Update"
    assert second.url == "https://openai.com/blog/reasoning-api"
    assert second.published_at == datetime(2026, 12, 8, 18, 30, tzinfo=timezone.utc)


def test_parse_feed_missing_link_skipped():
    """對應需求：「其他的網站就用其他方式去找資料」（欄位缺漏略過計數）。
    期望值：缺少 link 的 item 略過並計入 skipped=1，items=[]。
    """
    from sources.rss import parse_feed

    xml_text = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <title>Test Feed</title>
        <item>
          <title>No Link Item</title>
          <pubDate>Tue, 08 Dec 2026 18:00:00 GMT</pubDate>
        </item>
      </channel>
    </rss>
    """
    result = parse_feed(xml_text, source="rss:test")
    assert result.items == []
    assert result.skipped == 1


def test_parse_feed_empty_channel():
    """對應需求：「其他的網站就用其他方式去找資料」（空 feed 邊界）。
    期望值：channel 內沒有 item 時回傳 items=[]、skipped=0。
    """
    from sources.rss import parse_feed

    xml_text = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0">
      <channel>
        <title>Empty Feed</title>
      </channel>
    </rss>
    """
    result = parse_feed(xml_text, source="rss:empty")
    assert result.items == []
    assert result.skipped == 0
