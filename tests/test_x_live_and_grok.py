"""X 預算持久化來源（BudgetedXListSource）、Grok IMAP 收信與 4 語系 Podcast 的離線測試。"""

from datetime import datetime, timezone
from decimal import Decimal
from email.message import EmailMessage
import json
import xml.etree.ElementTree as ET

import pytest

from cli.podcast import generate_podcast_for_issue
from site_builder.build import build_site
from site_builder.feeds import build_public_feeds
from sources.grok_imap import GrokImapSource, parse_grok_email
from sources.registry import build_all_sources
from sources.x_live import BudgetedXListSource, load_budget_ledger


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("離線測試不准連網")

    monkeypatch.setattr("socket.socket.connect", blocked)
    monkeypatch.setattr("socket.socket.connect_ex", blocked)


def test_budgeted_x_list_source_records_spend_and_blocks_over_budget(tmp_path):
    ledger = tmp_path / "x_ledger.json"
    now = datetime(2026, 12, 10, 10, 0, tzinfo=timezone.utc)
    calls = []

    def fake_get(url, params):
        calls.append((url, params))
        return {
            "data": [
                {
                    "id": "1001",
                    "author_id": "u1",
                    "created_at": "2026-12-10T09:30:00Z",
                    "text": "Rumors say GPT-6 preview drops this week!",
                    "public_metrics": {"like_count": 500, "retweet_count": 120},
                }
            ],
            "includes": {"users": [{"id": "u1", "username": "ai_insider"}]},
        }

    src = BudgetedXListSource(
        bearer_token="fake-token",
        list_id="999",
        monthly_budget=Decimal("3.10"),  # 12 月 31 天 -> 每日 $0.10 -> 最多 20 則
        price_per_post=Decimal("0.005"),
        ledger_path=ledger,
        http_get=fake_get,
        now_fn=lambda: now,
    )
    since = datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc)
    items = src.fetch(since)
    assert len(items) == 1
    assert items[0].url == "https://x.com/ai_insider/status/1001"
    assert calls[0][1]["max_results"] == 20

    m_spent, d_spent = load_budget_ledger(ledger, now)
    assert m_spent == Decimal("0.005")
    assert d_spent == Decimal("0.005")

    # 跨日自動歸零當日花費，保留當月累計
    next_day = datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc)
    m2, d2 = load_budget_ledger(ledger, next_day)
    assert m2 == Decimal("0.005")
    assert d2 == Decimal("0")


def test_parse_grok_email_extracts_items_and_filters_since():
    msg = EmailMessage()
    msg["Subject"] = "Grok Daily AI Rumors"
    msg["From"] = "Grok <noreply@x.ai>"
    msg["Date"] = "Thu, 10 Dec 2026 06:00:00 +0000"
    msg.set_content(
        "OpenAI 傳本週釋出新推論模型\nhttps://x.com/sama/status/123456\n\n"
        "DeepMind 新開源權重外流測試\nhttps://x.com/demishassabis/status/789012\n"
    )
    parsed = parse_grok_email(msg.as_bytes())
    assert len(parsed.items) == 2
    assert parsed.items[0].source == "x_grok"
    assert parsed.items[0].url == "https://x.com/sama/status/123456"

    src = GrokImapSource(
        host="imap.gmail.com",
        user="u@example.com",
        password="app-password",
        sender_filter="grok",
        imap_fetch=lambda *a: [msg.as_bytes()],
    )
    fetched = src.fetch(datetime(2026, 12, 10, 5, 0, tzinfo=timezone.utc))
    assert len(fetched) == 2
    empty = src.fetch(datetime(2026, 12, 10, 7, 0, tzinfo=timezone.utc))
    assert empty == []


def test_build_all_sources_dynamically_enables_x_and_grok_when_env_set(monkeypatch):
    monkeypatch.setenv("X_BEARER_TOKEN", "tok")
    monkeypatch.setenv("X_LIST_ID", "12345")
    monkeypatch.setenv("IMAP_HOST", "imap.gmail.com")
    monkeypatch.setenv("IMAP_USER", "me@example.com")
    monkeypatch.setenv("IMAP_PASSWORD", "pw")
    sources = build_all_sources(lambda _: "", lambda _u, _p: [])
    names = [s.name for s in sources]
    assert "x" in names
    assert "x_grok" in names


def test_multilang_podcast_renders_four_lang_tabs_and_four_rss_feeds(tmp_path):
    out_dir = tmp_path / "output"
    pub_dir = tmp_path / "public"
    out_dir.mkdir()
    issue = {
        "date": "2026-12-10",
        "generated_at": "2026-12-10T07:00:00+08:00",
        "entries": [
            {
                "title": "Frontier AI Release",
                "summary": "Major breakthrough.",
                "url": "https://example.com/1",
                "category": "新模型",
                "score": 9,
                "source": "x",
                "published_at": "2026-12-10T01:00:00+00:00",
                "keywords": ["AI"],
                "related": [],
            }
        ],
        "top_urls": ["https://example.com/1"],
        "keywords": ["AI"],
        "learn": {
            "title": "動手試跑 AI Agent",
            "summary": "跟著官方文件 5 分鐘跑完第一個範例。",
            "url": "https://example.com/learn-guide",
            "category": "工具",
        },
        "sources": {"x": {"count": 1, "error": None}},
    }
    issue_path = out_dir / "2026-12-10.json"
    issue_path.write_text(json.dumps(issue, ensure_ascii=False), encoding="utf-8")

    def fake_tts(script, out_mp3, tts_engine, lang):
        out_mp3.write_bytes(b"ID3MP3" * 20)
        return "gemini-tts (gemini-3.1-flash-tts-preview)", 360.0

    for lang in ("zh-TW", "ja", "ko", "en"):
        generate_podcast_for_issue(
            issue_path,
            out_dir / "podcast",
            lang=lang,
            backend="template",
            tts_fn=fake_tts,
        )

    build_site(str(out_dir), str(pub_dir))
    index_html = (pub_dir / "index.html").read_text(encoding="utf-8")
    for lang in ("zh-TW", "ja", "ko", "en"):
        assert f'data-pod-lang="{lang}"' in index_html
    assert "https://open.spotify.com/show/3vPeNPZL1DPqoxuaNOhAq9" in index_html
    assert "https://podcasts.apple.com/podcast/id6845448336" in index_html
    assert "https://pca.st/65v4aou9" in index_html
    assert "https://open.spotify.com/show/4nj9H27TEg6J7uYamAebCq" in index_html
    assert "https://podcasts.apple.com/podcast/id6845451182" in index_html
    assert "https://open.spotify.com/show/19Jkx6hXA3RGfncuAYrW8Z" in index_html
    assert "https://open.spotify.com/show/2zkmV9pxyEPgr4Mcg6KsT1" in index_html
    assert (pub_dir / "audio" / "2026-12-10-ja.mp3").is_file()
    assert (pub_dir / "audio" / "2026-12-10-ko.mp3").is_file()
    assert (pub_dir / "audio" / "2026-12-10-en.mp3").is_file()

    feeds = build_public_feeds(str(out_dir), str(pub_dir), site_url="https://ai.example.org/")
    feed_names = {p.split("/")[-1] for p in feeds}
    assert {"podcast.xml", "podcast-ja.xml", "podcast-ko.xml", "podcast-en.xml"}.issubset(feed_names)

    ja_root = ET.fromstring((pub_dir / "podcast-ja.xml").read_text(encoding="utf-8"))
    ns = {"itunes": "http://www.itunes.com/dtds/podcast-1.0.dtd"}
    assert ja_root.findtext("./channel/language") == "ja"
    assert ja_root.findtext("./channel/itunes:owner/itunes:email", namespaces=ns) == "aipodcast19991231@gmail.com"
    assert ja_root.find("./channel/itunes:image", namespaces=ns).attrib["href"] == "https://ai.example.org/assets/cover-ja.jpg"
    assert ja_root.find("./channel/item/enclosure").attrib["url"] == "https://ai.example.org/audio/2026-12-10-ja.mp3"

    zh_root = ET.fromstring((pub_dir / "podcast.xml").read_text(encoding="utf-8"))
    zh_desc = zh_root.findtext("./channel/item/description") or ""
    assert "今日可以學什麼" in zh_desc
    assert "https://example.com/learn-guide" in zh_desc
    assert "https://example.com/1" in zh_desc


def test_bluesky_ai_source_parses_and_filters_ai_posts():
    from sources.bluesky import BlueskyAiSource

    payload = {
        "feed": [
            {
                "post": {
                    "uri": "at://did:plc:abc/app.bsky.feed.post/3kxyz",
                    "author": {"handle": "simonwillison.net"},
                    "record": {
                        "text": "Testing the new Gemini agent tooling today, super fast!",
                        "createdAt": "2026-12-10T05:00:00.000Z",
                    },
                    "likeCount": 80,
                    "repostCount": 15,
                    "replyCount": 4,
                }
            },
            {
                "post": {
                    "uri": "at://did:plc:abc/app.bsky.feed.post/3kcat",
                    "author": {"handle": "simonwillison.net"},
                    "record": {
                        "text": "Lovely sunny afternoon walk with my dog.",
                        "createdAt": "2026-12-10T05:30:00.000Z",
                    },
                    "likeCount": 100,
                }
            },
        ]
    }
    src = BlueskyAiSource(lambda u, p: payload, handles=("simonwillison.net",))
    items = src.fetch(datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc))
    assert len(items) == 1
    assert items[0].source == "bluesky"
    assert items[0].url == "https://bsky.app/profile/simonwillison.net/post/3kxyz"
    assert items[0].engagement == 114


def test_regional_podcast_selection_separates_tw_jp_kr_local_news():
    from cli.podcast import select_podcast_entries

    global_entries = [
        {
            "title": f"Global AI Breakthrough {i}",
            "summary": "Major model release.",
            "url": f"https://global.example.com/{i}",
            "category": "模型",
            "score": 8,
            "source": "rss:openai",
            "published_at": f"2026-12-11T0{i}:00:00+08:00",
            "related": [],
        }
        for i in range(1, 8)
    ]
    regional_entries = [
        {
            "title": "台灣 Meta Muse 開放註冊",
            "summary": "台灣用戶正式啟用。",
            "url": "https://tw.example.com/muse",
            "category": "工具",
            "score": 7,
            "source": "rss:inside_tw",
            "published_at": "2026-12-11T06:00:00+08:00",
            "related": [{"url": "https://tw2.example.com/muse", "source": "rss:technews_ai"}],
        },
        {
            "title": "日本企業向けAIエージェント提供開始",
            "summary": "日本市場向けリリース。",
            "url": "https://jp.example.com/agent",
            "category": "產業",
            "score": 7,
            "source": "rss:jp_itmedia_ai",
            "published_at": "2026-12-11T06:10:00+08:00",
            "related": [],
        },
        {
            "title": "한국 메타 뮤즈 AI 비서 출시",
            "summary": "한국 사용자 대상 출시.",
            "url": "https://kr.example.com/muse",
            "category": "工具",
            "score": 7,
            "source": "rss:kr_aitimes",
            "published_at": "2026-12-11T06:20:00+08:00",
            "related": [],
        },
    ]
    issue = {"date": "2026-12-11", "entries": global_entries + regional_entries}

    zh_urls = {e["url"] for e in select_podcast_entries(issue, lang="zh-TW")}
    ja_urls = {e["url"] for e in select_podcast_entries(issue, lang="ja")}
    ko_urls = {e["url"] for e in select_podcast_entries(issue, lang="ko")}
    en_urls = {e["url"] for e in select_podcast_entries(issue, lang="en")}

    assert "https://tw.example.com/muse" in zh_urls
    assert "https://jp.example.com/agent" not in zh_urls
    assert "https://kr.example.com/muse" not in zh_urls

    assert "https://jp.example.com/agent" in ja_urls
    assert "https://tw.example.com/muse" not in ja_urls

    assert "https://kr.example.com/muse" in ko_urls
    assert "https://tw.example.com/muse" not in ko_urls

    assert "https://tw.example.com/muse" not in en_urls
    assert "https://jp.example.com/agent" not in en_urls
    assert "https://kr.example.com/muse" not in en_urls


def test_seo_episode_title_and_social_json_and_bluesky_facets(tmp_path):
    from cli.podcast import build_seo_episode_title, extract_title_and_script
    from cli.social import build_url_facets

    ai_title, body = extract_title_and_script(
        "TITLE: Meta Muse 台灣開放、Nvidia 新動向\n小晴：早安大家好！\n阿凱：早安！"
    )
    assert ai_title == "Meta Muse 台灣開放、Nvidia 新動向"
    assert body.startswith("小晴：")
    assert "TITLE:" not in body

    seo = build_seo_episode_title("2026-12-12", [], lang="zh-TW", ai_title=ai_title)
    assert "Meta Muse" in seo
    assert "12/12" in seo

    # Fallback deterministic SEO title without ai_title
    # 語言檢查（2026-12-16 修正）：中文來源標題不得漏進日文標題，改走預設模板
    seo_fb = build_seo_episode_title(
        "2026-12-12",
        [{"title": "日立與Sakana AI結盟：推動國產AI"}],
        lang="ja",
    )
    assert "日立與Sakana AI結盟" not in seo_fb
    assert "2026-12-12" in seo_fb
    # 含假名的日文片語可正常組標題
    seo_ja = build_seo_episode_title(
        "2026-12-12",
        [{"title": "日立とSakana AIが提携：国産AIを推進"}],
        lang="ja",
    )
    assert "12/12" in seo_ja

    post_text = "🎧 最新快報\nSpotify: https://open.spotify.com/show/3vPeNPZL1DPqoxuaNOhAq9"
    facets = build_url_facets(post_text)
    assert len(facets) == 1
    bs = facets[0]["index"]["byteStart"]
    be = facets[0]["index"]["byteEnd"]
    assert post_text.encode("utf-8")[bs:be].decode("utf-8") == "https://open.spotify.com/show/3vPeNPZL1DPqoxuaNOhAq9"
