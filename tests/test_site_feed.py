"""第 5 輪 E1、E2：獨立快訊資料與 HTML 跳脫。"""

import json
from html.parser import HTMLParser

from site_builder.build import build_site


class MetaParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.http_equiv = []

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            self.http_equiv.append(dict(attrs).get("http-equiv", "").lower())


def write_inputs(tmp_path, feed_title):
    output = tmp_path / "output"
    public = tmp_path / "public"
    (output / "feed").mkdir(parents=True)
    daily_entry = {
        "title": "日報專屬標題", "summary": "日報摘要", "url": "https://ex.com/daily",
        "category": "研究", "score": 5, "source": "hn",
        "published_at": "2026-12-09T05:00:00+08:00", "keywords": [], "related": [],
    }
    daily = {
        "date": "2026-12-09", "generated_at": "2026-12-09T07:00:00+08:00",
        "entries": [daily_entry], "top_urls": ["https://ex.com/daily"],
        "keywords": [], "learn": None, "sources": {},
    }
    feed = {
        "updated_at": "2026-12-09T07:30:00+08:00",
        "entries": [{
            "title": feed_title, "summary": "快訊摘要", "url": "https://ex.com/feed",
            "category": "研究", "score": 7, "source": "hn",
            "published_at": "2026-12-09T07:20:00+08:00", "keywords": [], "related": [],
        }],
        "sources": {},
    }
    (output / "2026-12-09.json").write_text(json.dumps(daily, ensure_ascii=False), encoding="utf-8")
    (output / "feed" / "feed.json").write_text(json.dumps(feed, ensure_ascii=False), encoding="utf-8")
    return output, public


def test_e1_feed_json_overrides_daily_feed_without_becoming_an_issue(tmp_path):
    """依據：規格第 5 輪 E1；手算：feed entries 取代日報消息；+08:00 07:30 顯示 07:30，歷史與日報仍只含 12/9 日報。"""
    output_dir, public_dir = write_inputs(tmp_path, "快訊專屬標題")

    build_site(output_dir, public_dir)

    feed_html = (public_dir / "feed.html").read_text(encoding="utf-8")
    assert "快訊專屬標題" in feed_html
    assert "更新於 2026-12-09 07:30" in feed_html
    assert "日報專屬標題" not in feed_html
    archive_html = (public_dir / "archive.html").read_text(encoding="utf-8")
    assert "快訊專屬標題" not in archive_html
    assert "日報專屬標題" in archive_html
    assert {path.name for path in (public_dir / "daily").glob("*.html")} == {"2026-12-09.html"}
    for relative in ("index.html", "daily/2026-12-09.html"):
        daily_html = (public_dir / relative).read_text(encoding="utf-8")
        assert "快訊專屬標題" not in daily_html
        assert "日報專屬標題" in daily_html
    parser = MetaParser()
    parser.feed(feed_html)
    assert "refresh" not in parser.http_equiv


def test_e2_feed_title_is_html_escaped(tmp_path):
    """依據：規格第 5 輪 E2；手算：標題 <script>x</script> 的尖括號轉成 &lt; 與 &gt;，不能留下可執行標籤。"""
    output_dir, public_dir = write_inputs(tmp_path, "<script>x</script>")

    build_site(output_dir, public_dir)

    feed_html = (public_dir / "feed.html").read_text(encoding="utf-8")
    assert "&lt;script&gt;" in feed_html
    assert "<script>x" not in feed_html
