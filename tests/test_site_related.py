"""網站「另見」相關來源顯示測試（對應 docs/介面規格-第4輪.md 範例 5）。"""

import json
from pathlib import Path

from site_builder.build import build_site

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "site_related"


def test_site_shows_related_links_for_entries_with_related(tmp_path):
    """對應規格範例 5（有 related 情況）：
    fixture 中第 1 則（今日重點）與第 4 則（其他消息）皆有 related 陣列，
    建置後的 index.html、daily/2026-12-09.html、feed.html 皆須出現「另見」、
    全部 related 網址以及 target="_blank" rel="noopener"。
    """
    pub_dir = tmp_path / "public"
    build_site(str(FIXTURE_DIR), str(pub_dir))

    expected_urls = [
        "https://techcrunch.com/2026/12/08/nano-banana-3",
        "https://blog.google/technology/ai/nano-banana-3",
        "https://news.ycombinator.com/item?id=43000001",
        "https://theverge.com/2026/12/08/vision-benchmark",
    ]

    for rel_path in ("index.html", "daily/2026-12-09.html", "feed.html"):
        html_text = (pub_dir / rel_path).read_text(encoding="utf-8")
        assert "另見：" in html_text
        for url in expected_urls:
            assert f'href="{url}" target="_blank" rel="noopener"' in html_text
        assert html_text.count("另見：") == 2


def test_site_omits_related_label_when_no_related(tmp_path):
    """對應規格範例 5（沒有 related 情況）：
    所有 entry 的 related 為空陣列或省略時，任何頁面都不得出現「另見」。
    """
    out_dir = tmp_path / "output"
    pub_dir = tmp_path / "public"
    out_dir.mkdir()

    payload = {
        "date": "2026-12-09",
        "generated_at": "2026-12-09T07:00:00+08:00",
        "entries": [
            {
                "title": "無相關來源消息 A",
                "summary": "摘要 A",
                "url": "https://example.com/a",
                "category": "新模型",
                "score": 9,
                "source": "rss:openai",
                "published_at": "2026-12-08T10:00:00+00:00",
                "keywords": ["AI"],
                "related": [],
            },
            {
                "title": "無相關來源消息 B",
                "summary": "摘要 B",
                "url": "https://example.com/b",
                "category": "研究",
                "score": 6,
                "source": "hn",
                "published_at": "2026-12-08T09:00:00+00:00",
                "keywords": [],
            },
        ],
        "top_urls": ["https://example.com/a"],
        "keywords": [],
        "learn": None,
        "sources": {"openai": {"count": 1, "error": None}},
    }
    (out_dir / "2026-12-09.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )

    build_site(str(out_dir), str(pub_dir))

    for rel_path in ("index.html", "daily/2026-12-09.html", "feed.html"):
        html_text = (pub_dir / rel_path).read_text(encoding="utf-8")
        assert "另見" not in html_text


def test_site_escapes_related_source_and_blocks_unsafe_related_url(tmp_path):
    """推導：related 的 source 與 url 若含惡意標籤或 javascript: 協定，必須 escape 並擋掉不安全協定。"""
    out_dir = tmp_path / "output"
    pub_dir = tmp_path / "public"
    out_dir.mkdir()

    payload = {
        "date": "2026-12-09",
        "generated_at": "2026-12-09T07:00:00+08:00",
        "entries": [
            {
                "title": "安全測試",
                "summary": "摘要",
                "url": "https://example.com/main",
                "category": "產業",
                "score": 8,
                "source": "rss:openai",
                "published_at": "2026-12-08T10:00:00+00:00",
                "keywords": [],
                "related": [
                    {
                        "url": 'https://example.com/r?a=1&b="2"',
                        "source": "<script>alert(1)</script>",
                    },
                    {
                        "url": "javascript:alert(2)",
                        "source": "rss:bad_link",
                    },
                ],
            }
        ],
        "top_urls": ["https://example.com/main"],
        "keywords": [],
        "learn": None,
        "sources": {},
    }
    (out_dir / "2026-12-09.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )

    build_site(str(out_dir), str(pub_dir))
    index_html = (pub_dir / "index.html").read_text(encoding="utf-8")
    assert "<script>alert(1)</script>" not in index_html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in index_html
    assert "javascript:alert(2)" not in index_html
    assert 'href="https://example.com/r?a=1&amp;b=&quot;2&quot;" target="_blank" rel="noopener"' in index_html
