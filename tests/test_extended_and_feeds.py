"""擴充來源（GitHub AI、HF 熱門模型、RSS AI 過濾、26 來源清單）與公開訂閱 Feed 的離線測試。"""

from datetime import datetime, timezone
import json
import xml.etree.ElementTree as ET

import pytest

from site_builder.build import build_site
from site_builder.feeds import build_public_feeds
from sources.github_ai import GitHubAiSource, parse_github_ai
from sources.hf_models import HfModelsSource, parse_hf_models
from sources.registry import EXTRA_RSS_FEEDS, build_all_sources
from sources.rss import RssSource


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("離線測試不准連網")

    monkeypatch.setattr("socket.socket.connect", blocked)
    monkeypatch.setattr("socket.socket.connect_ex", blocked)


def test_parse_github_ai_and_source_filtering():
    payload = {
        "items": [
            {
                "full_name": "org/ai-agent",
                "html_url": "https://github.com/org/ai-agent",
                "description": "Autonomous AI coding agent",
                "stargazers_count": 4200,
                "language": "Python",
                "pushed_at": "2026-12-09T12:00:00Z",
                "owner": {"login": "org"},
            },
            {
                "full_name": "org/old-repo",
                "html_url": "https://github.com/org/old-repo",
                "description": "Old project",
                "stargazers_count": 900,
                "pushed_at": "2026-12-01T00:00:00Z",
            },
            {"full_name": "broken-missing-url"},
        ]
    }
    parsed = parse_github_ai(payload)
    assert len(parsed.items) == 2
    assert parsed.skipped == 1
    assert parsed.items[0].source == "github_ai"
    assert parsed.items[0].engagement == 4200
    assert "Python" in parsed.items[0].text_excerpt

    calls = []

    def fake_get_json(url, params):
        calls.append((url, params))
        return payload

    src = GitHubAiSource(fake_get_json, max_items=3)
    since = datetime(2026, 12, 8, 0, 0, tzinfo=timezone.utc)
    fetched = src.fetch(since)
    assert len(fetched) == 1
    assert fetched[0].url == "https://github.com/org/ai-agent"
    assert calls[0][0] == "https://api.github.com/search/repositories"


def test_parse_hf_models_and_source_filtering():
    payload = [
        {
            "id": "Qwen/Qwen4-35B-A3B",
            "createdAt": "2026-12-09T08:00:00.000Z",
            "likes": 5120,
            "downloads": 120000,
            "pipeline_tag": "text-generation",
            "library_name": "transformers",
        },
        {
            "id": "old/model",
            "createdAt": "2026-11-01T00:00:00.000Z",
            "likes": 100,
            "downloads": 500,
        },
        {"id": "missing-date"},
    ]
    parsed = parse_hf_models(payload)
    assert len(parsed.items) == 2
    assert parsed.skipped == 1
    assert parsed.items[0].url == "https://huggingface.co/Qwen/Qwen4-35B-A3B"
    assert parsed.items[0].author == "Qwen"
    assert parsed.items[0].engagement == 5120

    src = HfModelsSource(lambda url, params: payload, max_items=5)
    since = datetime(2026, 12, 8, 0, 0, tzinfo=timezone.utc)
    fetched = src.fetch(since)
    assert [i.url for i in fetched] == ["https://huggingface.co/Qwen/Qwen4-35B-A3B"]


def test_rss_source_ai_filter():
    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Mix</title>
      <item>
        <title>新款 LLM 推論速度翻倍</title>
        <link>https://example.com/ai</link>
        <pubDate>Wed, 09 Dec 2026 10:00:00 GMT</pubDate>
        <description>OpenAI 與開源社群測試新模型</description>
      </item>
      <item>
        <title>台北週末咖啡節登場</title>
        <link>https://example.com/coffee</link>
        <pubDate>Wed, 09 Dec 2026 10:00:00 GMT</pubDate>
        <description>手工甜點與手沖咖啡市集</description>
      </item>
    </channel></rss>
    """
    src = RssSource("mix", "https://example.com/rss", lambda _: xml, ai_filter=True)
    items = src.fetch(datetime(2026, 12, 9, 0, 0, tzinfo=timezone.utc))
    assert [i.url for i in items] == ["https://example.com/ai"]


def test_build_all_sources_count_and_unique_names():
    sources = build_all_sources(lambda _: "", lambda _u, _p: [])
    assert len(sources) == 12 + len(EXTRA_RSS_FEEDS) + 3
    names = [s.name for s in sources]
    assert len(names) == len(set(names))
    assert "github_ai" in names
    assert "hf_models" in names
    assert "bluesky" in names
    assert "technews_ai" in names
    assert "mit_tr_ai" in names


def test_build_public_feeds_outputs_valid_rss_json_and_sitemap(tmp_path):
    out_dir = tmp_path / "output"
    pub_dir = tmp_path / "public"
    (out_dir / "feed").mkdir(parents=True)

    daily = {
        "date": "2026-12-09",
        "generated_at": "2026-12-09T07:00:00+08:00",
        "entries": [
            {
                "title": "測試 AI 日報標題 & 特殊字元 <safe>",
                "summary": "這是中文摘要",
                "url": "https://example.com/daily-1",
                "category": "新模型",
                "score": 9,
                "source": "rss:openai",
                "published_at": "2026-12-09T02:00:00+00:00",
                "keywords": ["OpenAI", "Agent"],
                "related": [],
            }
        ],
        "top_urls": ["https://example.com/daily-1"],
        "keywords": ["Agent"],
        "learn": {
            "title": "學習推薦",
            "summary": "動手實作",
            "url": "https://example.com/daily-1",
            "category": "開發工具",
            "score": 8,
        },
        "sources": {"openai": {"count": 1, "error": None}},
    }
    feed = {
        "updated_at": "2026-12-09T18:30:00+08:00",
        "entries": [
            {
                "title": "即時快訊：GitHub AI 新專案",
                "summary": "高星數開源專案釋出",
                "url": "https://github.com/org/ai-agent",
                "category": "開發工具",
                "score": 8,
                "source": "github_ai",
                "published_at": "2026-12-09T10:15:00+00:00",
                "keywords": ["GitHub", "Agent"],
                "related": [],
            }
        ],
        "sources": {"github_ai": {"count": 1, "error": None}},
    }
    (out_dir / "2026-12-09.json").write_text(json.dumps(daily, ensure_ascii=False), encoding="utf-8")
    (out_dir / "feed" / "feed.json").write_text(json.dumps(feed, ensure_ascii=False), encoding="utf-8")

    build_site(str(out_dir), str(pub_dir))
    feed_files = build_public_feeds(
        str(out_dir), str(pub_dir), site_url="https://ai.example.org"
    )
    assert len(feed_files) == 5

    # 驗證 XML 皆為合法 RSS / Sitemap
    rss_root = ET.fromstring((pub_dir / "rss.xml").read_text(encoding="utf-8"))
    assert rss_root.tag == "rss"
    rss_items = rss_root.findall("./channel/item")
    assert len(rss_items) == 1
    assert rss_items[0].findtext("link") == "https://github.com/org/ai-agent"

    daily_root = ET.fromstring((pub_dir / "daily.xml").read_text(encoding="utf-8"))
    daily_items = daily_root.findall("./channel/item")
    assert len(daily_items) == 1
    assert daily_items[0].findtext("link") == "https://ai.example.org/daily/2026-12-09.html"

    # 驗證 JSON Feed 1.1
    jf = json.loads((pub_dir / "feed.json").read_text(encoding="utf-8"))
    assert jf["version"] == "https://jsonfeed.org/version/1.1"
    assert jf["feed_url"] == "https://ai.example.org/feed.json"
    assert jf["_ai_daily"]["updated_at"] == "2026-12-09T18:30:00+08:00"
    assert jf["items"][0]["url"] == "https://github.com/org/ai-agent"

    # 驗證 sitemap 與 robots
    sitemap_text = (pub_dir / "sitemap.xml").read_text(encoding="utf-8")
    assert "https://ai.example.org/daily/2026-12-09.html" in sitemap_text
    robots_text = (pub_dir / "robots.txt").read_text(encoding="utf-8")
    assert "Sitemap: https://ai.example.org/sitemap.xml" in robots_text

    # 驗證網站 HTML 已移除訂閱彈窗與架構專區，且快訊頁含互動控制項
    index_html = (pub_dir / "index.html").read_text(encoding="utf-8")
    assert "subscribe-modal" not in index_html
    assert 'id="architecture"' not in index_html
    feed_html = (pub_dir / "feed.html").read_text(encoding="utf-8")
    assert "feed-search-input" in feed_html
    assert "source-filter" in feed_html
    assert "live-update-banner" in feed_html


def test_build_theme_showcase_has_all_ten_styles(tmp_path):
    from site_builder.themes import THEMES, build_theme_showcase

    out_dir = tmp_path / "output"
    pub_dir = tmp_path / "public"
    out_dir.mkdir()
    files = build_theme_showcase(str(out_dir), str(pub_dir))
    assert len(files) == 2
    assert len(THEMES) == 10
    html_text = (pub_dir / "themes.html").read_text(encoding="utf-8")
    css_text = (pub_dir / "assets" / "themes.css").read_text(encoding="utf-8")
    for theme in THEMES:
        assert f'data-pick-theme="{theme["id"]}"' in html_text
        assert f'[data-style="{theme["id"]}"]' in css_text
