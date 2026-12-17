"""重要度分數範圍（1–10 分）與未評分（0 分）處理測試。"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import re

import pytest

from cli.podcast import select_podcast_entries
from core.models import Item
from core.score import importance
from llm.summarizer import FakeSummarizer
from site_builder.build import build_site
from site_builder.feeds import build_public_feeds
from site_builder.themes import build_theme_showcase


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (1, 1),
        (10, 10),
        (8, 8),
        ("8", 8),
        (7.6, 7),
        (0, 0),
        (-1, 0),
        (11, 0),
        (10.5, 0),
        (336427, 0),
        (True, 0),
        (None, 0),
        ("abc", 0),
        (float("nan"), 0),
        (float("inf"), 0),
    ],
)
def test_importance_range_and_invalid_values(raw, expected):
    """期望值（主管手算）：
    1→1、10→10、8→8、"8"→8、7.6→7；
    0、-1、11、10.5、336427、True、None、"abc"、float("nan")、float("inf")→0。
    """
    assert importance(raw) == expected


def test_fake_summarizer_returns_zero_score_for_high_engagement():
    """期望值（主管手算）：FakeSummarizer 對 engagement=339190 的 item 回傳 score 0。"""
    item = Item(
        source="github_ai",
        url="https://github.com/example/mega-repo",
        title="Mega Repo",
        published_at=datetime(2026, 12, 12, 1, 0, tzinfo=timezone.utc),
        engagement=339190,
    )
    entry = FakeSummarizer().summarize(item)
    assert entry.score == 0


def _make_three_score_dataset(tmp_path):
    """建立含 [score 336427、9、4] 三則新聞的測試資料與最小 podcast 檔（以產出 social.json）。"""
    out_dir = tmp_path / "output"
    pub_dir = tmp_path / "public"
    out_dir.mkdir(parents=True)
    (out_dir / "podcast").mkdir(parents=True)

    entries = [
        {
            "title": "未評分高星數專案",
            "summary": "這是舊資料殘留的 engagement 當分數",
            "url": "https://example.com/unscored",
            "category": "開發工具",
            "score": 336427,
            "source": "github_ai",
            "published_at": "2026-12-12T06:00:00+08:00",
            "keywords": ["GitHub"],
            "related": [],
        },
        {
            "title": "九分頭條大突破",
            "summary": "這是 9 分的重要新聞",
            "url": "https://example.com/score-9",
            "category": "新模型",
            "score": 9,
            "source": "rss:openai",
            "published_at": "2026-12-12T06:00:00+08:00",
            "keywords": ["OpenAI"],
            "related": [],
        },
        {
            "title": "四分一般動態",
            "summary": "這是 4 分的一般新聞",
            "url": "https://example.com/score-4",
            "category": "產業",
            "score": 4,
            "source": "hn",
            "published_at": "2026-12-12T06:00:00+08:00",
            "keywords": ["AI"],
            "related": [],
        },
    ]

    issue = {
        "date": "2026-12-12",
        "generated_at": "2026-12-12T07:00:00+08:00",
        "entries": entries,
        "top_urls": [
            "https://example.com/unscored",
            "https://example.com/score-9",
            "https://example.com/score-4",
        ],
        "keywords": ["OpenAI", "GitHub"],
        "learn": None,
        "sources": {
            "github_ai": {"count": 1, "error": None},
            "rss:openai": {"count": 1, "error": None},
            "hn": {"count": 1, "error": None},
        },
    }
    (out_dir / "2026-12-12.json").write_text(
        json.dumps(issue, ensure_ascii=False), encoding="utf-8"
    )
    # 建最小 mp3 與 meta，讓 build_public_feeds 產出 social.json
    (out_dir / "podcast" / "2026-12-12.mp3").write_bytes(b"ID3fake")
    (out_dir / "podcast" / "2026-12-12.json").write_text(
        json.dumps(
            {
                "date": "2026-12-12",
                "title": "AI 每日日報 2026-12-12",
                "duration_sec": 180,
                "generated_at": "2026-12-12T07:05:00+08:00",
                "script": "Maya：早安！\nLiam：早安！",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return out_dir, pub_dir


def test_outputs_never_exceed_ten_and_rank_unscored_last(tmp_path):
    """期望值（主管手算）：
    用 [score 336427、9、4] 三則建每日頁、首頁、RSS、feed.json、social.json、主題頁：
    - 輸出裡 (\\d+)\\s*/\\s*10 與 "score"、data-score 的數字沒有一個大於 10；
    - 找不到「336427」；
    - 9 那則排第一；
    - 沒評分那則沒有重要度標籤；
    - 「重要」數量是 1。
    """
    out_dir, pub_dir = _make_three_score_dataset(tmp_path)

    build_site(str(out_dir), str(pub_dir))
    build_public_feeds(str(out_dir), str(pub_dir))
    build_theme_showcase(str(out_dir), str(pub_dir))

    target_files = [
        pub_dir / "daily" / "2026-12-12.html",
        pub_dir / "index.html",
        pub_dir / "feed.html",
        pub_dir / "rss.xml",
        pub_dir / "daily.xml",
        pub_dir / "feed.json",
        pub_dir / "social.json",
        pub_dir / "themes.html",
    ]

    for path in target_files:
        assert path.is_file(), f"缺少輸出檔：{path.name}"
        text = path.read_text(encoding="utf-8")

        assert "336427" not in text, f"{path.name} 出現 336427"

        for m in re.finditer(r"(\d+)\s*/\s*10", text):
            assert int(m.group(1)) <= 10, f"{path.name} 出現超過 10 分：{m.group(0)}"

        for m in re.finditer(r'"score"\s*:\s*(-?\d+)', text):
            assert int(m.group(1)) <= 10, f"{path.name} 出現超過 10 的 JSON score：{m.group(0)}"

        for m in re.finditer(r'data-score="(-?\d+)"', text):
            assert int(m.group(1)) <= 10, f"{path.name} 出現超過 10 的 data-score：{m.group(0)}"

    # 9 那則排第一（在 4 與未評分之前）
    for rel in (
        "daily/2026-12-12.html",
        "index.html",
        "feed.html",
        "rss.xml",
        "feed.json",
        "social.json",
        "themes.html",
    ):
        text = (pub_dir / rel).read_text(encoding="utf-8")
        pos_9 = text.index("九分頭條大突破")
        pos_4 = text.index("四分一般動態")
        pos_u = text.index("未評分高星數專案")
        assert pos_9 < pos_4 < pos_u, f"{rel} 排序錯誤：pos_9={pos_9}, pos_4={pos_4}, pos_u={pos_u}"

    # 沒評分那則沒有重要度標籤（也不顯示 /10）
    daily_html = (pub_dir / "daily" / "2026-12-12.html").read_text(encoding="utf-8")
    daily_articles = [
        a for a in re.findall(r"<article\b[^>]*>.*?</article>", daily_html, re.S)
        if "未評分高星數專案" in a
    ]
    assert len(daily_articles) == 1
    assert "重要度" not in daily_articles[0]
    assert "/10" not in daily_articles[0]

    themes_html = (pub_dir / "themes.html").read_text(encoding="utf-8")
    theme_cards = [
        a for a in re.findall(r'<article class="p-card">.*?</article>', themes_html, re.S)
        if "未評分高星數專案" in a
    ]
    assert len(theme_cards) == 1
    assert "/10" not in theme_cards[0]
    assert "p-score" not in theme_cards[0]

    rss_xml = (pub_dir / "rss.xml").read_text(encoding="utf-8")
    rss_items = [
        i for i in re.findall(r"<item>.*?</item>", rss_xml, re.S)
        if "未評分高星數專案" in i
    ]
    assert len(rss_items) == 1
    assert "重要度" not in rss_items[0]
    assert "/10" not in rss_items[0]

    # 「重要」數量是 1（只有 9 分那則 >= 8）
    assert '<span class="stat-value">1</span><span class="stat-label">重點快報（≥8分）</span>' in daily_html
    index_html = (pub_dir / "index.html").read_text(encoding="utf-8")
    assert '<span class="stat-value">1</span><span class="stat-label">重點快報 ≥8分</span>' in index_html
    feed_html = (pub_dir / "feed.html").read_text(encoding="utf-8")
    assert "只看重點 (1)" in feed_html


def test_podcast_select_all_unscored_caps_at_9_and_keeps_all_when_under_9():
    """期望值（主管手算）：
    12 則全部 score 0 → Podcast 選 9 則（依合報數、時間排序）；
    5 則全部 score 0 → 選 5 則。
    """
    entries_12 = [
        {
            "title": f"新聞 {i}",
            "url": f"https://example.com/u-{i}",
            "score": 0,
            "source": "hn",
            "published_at": f"2026-12-12T{i:02d}:00:00+00:00",
            "related": [{"url": "https://r.example.com/1"}] if i == 3 else [],
        }
        for i in range(12)
    ]
    picked_12 = select_podcast_entries({"entries": entries_12}, lang="zh-TW")
    assert len(picked_12) == 9
    # 有合報數的 i=3 排第一，其餘依時間由新到舊（11, 10, 9, ...）
    assert picked_12[0]["url"] == "https://example.com/u-3"
    assert picked_12[1]["url"] == "https://example.com/u-11"

    entries_5 = entries_12[:5]
    picked_5 = select_podcast_entries({"entries": entries_5}, lang="zh-TW")
    assert len(picked_5) == 5


def test_podcast_select_four_scored_9_beat_eight_raw_336427():
    """期望值（主管手算）：
    12 則裡 4 則是 9 分、其他 8 則是 336427 → 選到的前 4 則就是那 4 則 9 分。
    """
    entries = [
        {
            "title": f"未評分 {i}",
            "url": f"https://example.com/raw-{i}",
            "score": 336427,
            "source": "github_ai",
            "published_at": f"2026-12-12T1{i}:00:00+00:00",
            "related": [],
        }
        for i in range(8)
    ] + [
        {
            "title": f"九分 {i}",
            "url": f"https://example.com/nine-{i}",
            "score": 9,
            "source": "rss:openai",
            "published_at": f"2026-12-12T0{i}:00:00+00:00",
            "related": [],
        }
        for i in range(4)
    ]
    picked = select_podcast_entries({"entries": entries}, lang="zh-TW")
    assert len(picked) >= 4
    expected_top4 = {f"https://example.com/nine-{i}" for i in range(4)}
    assert {e["url"] for e in picked[:4]} == expected_top4
