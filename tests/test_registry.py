"""第 2 輪固定來源清單與注入介面的測試。"""

from datetime import datetime, timezone

import pytest

EXPECTED_RSS_FEEDS = [
    ("openai", "https://openai.com/news/rss.xml"),
    ("deepmind", "https://deepmind.google/blog/rss.xml"),
    ("google_ai", "https://blog.google/technology/ai/rss/"),
    ("microsoft_ai", "https://news.microsoft.com/source/topics/ai/feed/"),
    ("nvidia", "https://blogs.nvidia.com/feed/"),
    ("huggingface", "https://huggingface.co/blog/feed.xml"),
    ("mistral", "https://mistral.ai/news/rss"),
    ("techcrunch_ai", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("theverge_ai", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
    ("ithome_ai", "https://www.ithome.com.tw/rss/ai", "Asia/Taipei"),  # 第 3 輪規格 A：iThome 時間沒有時區，實為台灣時間
]


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("離線測試不准連網")

    monkeypatch.setattr("socket.socket.connect", blocked)
    monkeypatch.setattr("socket.socket.connect_ex", blocked)


def test_rss_feeds_match_spec_urls_and_order():
    """規格的十組名稱和網址逐字比對；期望常數直接來自規格，未從 registry 推導。"""
    from sources.registry import RSS_FEEDS

    assert RSS_FEEDS == EXPECTED_RSS_FEEDS


def test_build_sources_order_and_injected_clients():
    """範例 7：10 RSS+HN+HF=12；逐一 fetch 空回應，各 RSS 讀對應網址，兩 API 各一次。"""
    from sources.hf_papers import HfPapersSource
    from sources.hn import HnSource
    from sources.registry import build_sources
    from sources.rss import RssSource

    text_calls = []
    json_calls = []

    def fake_get_text(url):
        text_calls.append(url)
        return '<rss version="2.0"><channel><title>Empty</title></channel></rss>'

    def fake_get_json(url, params):
        json_calls.append((url, params))
        if url == "https://hn.algolia.com/api/v1/search_by_date":
            return {"hits": []}
        assert url == "https://huggingface.co/api/daily_papers"
        return []

    sources = build_sources(fake_get_text, fake_get_json)
    assert len(sources) == 12
    assert [source.name for source in sources] == [
        "openai", "deepmind", "google_ai", "microsoft_ai", "nvidia",
        "huggingface", "mistral", "techcrunch_ai", "theverge_ai", "ithome_ai",
        "hn", "hf_papers",
    ]
    assert all(isinstance(source, RssSource) for source in sources[:10])
    assert isinstance(sources[10], HnSource)
    assert isinstance(sources[11], HfPapersSource)
    for source in sources:
        assert source.fetch(datetime(2026, 12, 8, tzinfo=timezone.utc)) == []
    assert text_calls == [feed[1] for feed in EXPECTED_RSS_FEEDS]
    assert json_calls == [
        ("https://hn.algolia.com/api/v1/search_by_date", {
            "tags": "story", "numericFilters": "created_at_i>1796688000,points>=50",
            "hitsPerPage": 200,
        }),
        ("https://huggingface.co/api/daily_papers", {"limit": 100}),
    ]


def test_x_source_exposes_name():
    """XApiSource 新增固定 name='x'；無須建構或發出 X 請求即可檢查類別屬性。"""
    from sources.x_api import XApiSource

    assert XApiSource.name == "x"
