"""Atom 時間優先順序與 RssSource 的離線測試。"""

from datetime import datetime, timezone
from pathlib import Path

import pytest

FIXTURE = Path(__file__).parent / "fixtures" / "round2_atom.xml"


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("離線測試不准連網")

    monkeypatch.setattr("socket.socket.connect", blocked)
    monkeypatch.setattr("socket.socket.connect_ex", blocked)


def test_parse_atom_published_then_updated():
    """範例 5：08:00+08=00:00Z 優先於 updated；00:00-04=04:00Z；缺兩者算 1。"""
    from sources.rss import parse_feed

    result = parse_feed(FIXTURE.read_text(encoding="utf-8"), source="rss:fixture")
    assert len(result.items) == 2
    assert result.skipped == 1
    assert [item.source for item in result.items] == ["rss:fixture", "rss:fixture"]
    assert [item.title for item in result.items] == ["Published AI story", "Updated AI story"]
    assert [item.url for item in result.items] == [
        "https://example.com/published", "https://example.com/updated",
    ]
    assert [item.published_at for item in result.items] == [
        datetime(2026, 12, 8, tzinfo=timezone.utc),
        datetime(2026, 12, 8, 4, tzinfo=timezone.utc),
    ]


def test_rss_source_name_single_call_and_since():
    """範例 6：since=04:00Z 排除 00:00Z，保留恰好 04:00Z；來源名加 rss:，只讀一次。"""
    from sources.rss import RssSource

    calls = []

    def fake_get_text(url):
        calls.append(url)
        return FIXTURE.read_text(encoding="utf-8")

    source = RssSource(name="fixture", url="https://example.com/atom", http_get_text=fake_get_text)
    items = source.fetch(datetime(2026, 12, 8, 4, tzinfo=timezone.utc))
    assert source.name == "fixture"
    assert calls == ["https://example.com/atom"]
    assert len(items) == 1
    assert items[0].source == "rss:fixture"
    assert items[0].url == "https://example.com/updated"
    assert items[0].published_at == datetime(2026, 12, 8, 4, tzinfo=timezone.utc)


def test_atom_missing_link_is_skipped():
    """第 1 輪缺 link 需略過的規則也適用 Atom，唯一 entry 缺 link → 0 則、skipped=1。"""
    from sources.rss import parse_feed

    result = parse_feed('''<feed xmlns="http://www.w3.org/2005/Atom">
      <title>Missing link</title><entry><title>AI story</title>
      <published>2026-12-08T00:00:00Z</published></entry></feed>''', source="rss:fixture")
    assert result.items == []
    assert result.skipped == 1
