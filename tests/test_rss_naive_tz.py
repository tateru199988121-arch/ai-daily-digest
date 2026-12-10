from datetime import datetime, timezone
from pathlib import Path

from sources.registry import build_sources
from sources.rss import RssSource, parse_feed

FIXTURE = Path(__file__).parent / "fixtures" / "rss_naive_tz.xml"


def test_parse_feed_with_naive_tz():
    """推導：2026-12-08 19:57 視為台灣時間（UTC+8），減 8 小時為 2026-12-08T11:57:00Z。"""
    xml = FIXTURE.read_text(encoding="utf-8")
    result = parse_feed(xml, source="rss:ithome_ai", naive_tz="Asia/Taipei")

    assert result.skipped == 0
    assert len(result.items) == 1
    assert result.items[0].published_at == datetime(2026, 12, 8, 11, 57, tzinfo=timezone.utc)


def test_parse_feed_without_naive_tz_skips_naive_time():
    """推導：未指定 naive_tz 時，沒有時區的 2026-12-08 19:57 依既有規格略過並計入 skipped=1。"""
    xml = FIXTURE.read_text(encoding="utf-8")
    result = parse_feed(xml, source="rss:ithome_ai")

    assert result.items == []
    assert result.skipped == 1


def test_rss_source_passes_naive_tz():
    """推導：2026-12-08 19:57+08:00 等於 11:57Z，since=11:00Z 應保留、since=12:00Z 應濾掉。"""
    xml = FIXTURE.read_text(encoding="utf-8")
    source = RssSource(
        name="ithome_ai",
        url="https://www.ithome.com.tw/rss/ai",
        http_get_text=lambda _url: xml,
        naive_tz="Asia/Taipei",
    )

    kept = source.fetch(datetime(2026, 12, 8, 11, 0, tzinfo=timezone.utc))
    filtered = source.fetch(datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc))

    assert len(kept) == 1
    assert kept[0].published_at == datetime(2026, 12, 8, 11, 57, tzinfo=timezone.utc)
    assert filtered == []


def test_build_sources_has_12_and_ithome_uses_taipei_tz():
    """推導：共 12 個來源（10 RSS + hn + hf_papers），其中 ithome_ai 帶 Asia/Taipei，其餘 RSS 為 None。"""
    sources = build_sources(lambda _url: "", lambda _url, _params: {})

    assert len(sources) == 12
    by_name = {s.name: s for s in sources}
    assert by_name["ithome_ai"].naive_tz == "Asia/Taipei"
    for name in (
        "openai",
        "deepmind",
        "google_ai",
        "microsoft_ai",
        "nvidia",
        "huggingface",
        "mistral",
        "techcrunch_ai",
        "theverge_ai",
    ):
        assert by_name[name].naive_tz is None
