"""每日動態長度雙人通勤 AI Podcast 生成與網站播放器整合的離線測試。"""

import json
import xml.etree.ElementTree as ET

import pytest

from cli.podcast import (
    build_template_script,
    clean_script_for_tts,
    generate_podcast_for_issue,
    parse_dialogue_turns,
    prune_old_podcasts,
    select_podcast_entries,
    target_char_range,
)
from site_builder.build import build_site
from site_builder.feeds import build_public_feeds


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("離線測試不准連網")

    monkeypatch.setattr("socket.socket.connect", blocked)
    monkeypatch.setattr("socket.socket.connect_ex", blocked)


def test_dynamic_selection_scales_with_important_news_count():
    # 大新聞日：12 則 >=8 分 → 自動挑選前 9 則並拉長目標字數
    busy_issue = {
        "entries": [
            {"title": f"大事 {i}", "score": 9 if i < 2 else 8, "url": f"https://ex.com/{i}"}
            for i in range(12)
        ]
    }
    picked_busy = select_podcast_entries(busy_issue)
    assert len(picked_busy) == 9
    assert target_char_range(len(picked_busy)) == (3000, 3300)

    # 清淡日：僅 2 則新聞 → 精簡不灌水
    quiet_issue = {
        "entries": [
            {"title": "小事 A", "score": 6, "url": "https://ex.com/a"},
            {"title": "小事 B", "score": 5, "url": "https://ex.com/b"},
        ]
    }
    picked_quiet = select_podcast_entries(quiet_issue)
    assert len(picked_quiet) == 2
    assert target_char_range(len(picked_quiet)) == (3000, 3300)


def test_clean_and_parse_dual_speaker_dialogue():
    cleaned = clean_script_for_tts(
        "小晴: **重點** (笑) https://example.com/a\n阿凱：沒錯，這點很重要！"
    )
    assert "**" not in cleaned
    assert "(笑)" not in cleaned
    assert "https://" not in cleaned
    turns = parse_dialogue_turns(cleaned)
    assert turns[0][0] == "小晴"
    assert turns[1][0] == "阿凱"


def test_build_template_script_has_two_speakers():
    issue = {
        "date": "2026-12-10",
        "entries": [
            {"title": "新模型發佈", "summary": "推論速度翻倍。", "url": "https://ex.com/1", "score": 9},
            {"title": "開源工具更新", "summary": "支援多代理協作。", "url": "https://ex.com/2", "score": 8},
        ],
        "keywords": ["Agent", "Gemini"],
        "learn": {"title": "實作 Agent 指南", "summary": "從零打造工具代理。"},
    }
    script = build_template_script(issue)
    assert "小晴：" in script
    assert "阿凱：" in script
    assert "新模型發佈" in script


def test_generate_podcast_prunes_old_and_renders_player_and_rss(tmp_path):
    out_dir = tmp_path / "output"
    pub_dir = tmp_path / "public"
    out_dir.mkdir()
    podcast_dir = out_dir / "podcast"

    issue = {
        "date": "2026-12-10",
        "generated_at": "2026-12-10T07:00:00+08:00",
        "entries": [
            {
                "title": "重大 AI 突破",
                "summary": "中文摘要內容",
                "url": "https://example.com/news-1",
                "category": "新模型",
                "score": 9,
                "source": "rss:openai",
                "published_at": "2026-12-10T01:00:00+00:00",
                "keywords": ["AI"],
                "related": [],
            }
        ],
        "top_urls": ["https://example.com/news-1"],
        "keywords": ["AI"],
        "learn": None,
        "sources": {"openai": {"count": 1, "error": None}},
    }
    issue_path = out_dir / "2026-12-10.json"
    issue_path.write_text(json.dumps(issue, ensure_ascii=False), encoding="utf-8")

    podcast_dir.mkdir()
    for old_day in ("2026-12-01", "2026-12-02"):
        (podcast_dir / f"{old_day}.mp3").write_bytes(b"OLDMP3")
        (podcast_dir / f"{old_day}.json").write_text("{}", encoding="utf-8")

    def fake_tts(script, out_mp3, tts_engine):
        out_mp3.write_bytes(b"ID3FAKEAUDIO" * 10)
        return "gemini-tts (gemini-3.1-flash-tts-preview)", 420.0

    mp3 = generate_podcast_for_issue(
        issue_path,
        podcast_dir,
        backend="template",
        tts_engine="auto",
        keep_latest=2,
        tts_fn=fake_tts,
    )
    assert mp3.is_file()
    assert not (podcast_dir / "2026-12-01.mp3").exists()
    assert (podcast_dir / "2026-12-02.mp3").exists()

    generated = build_site(str(out_dir), str(pub_dir))
    assert (pub_dir / "audio" / "2026-12-10.mp3").is_file()
    assert any(p.endswith("audio/2026-12-10.mp3") for p in generated)

    index_html = (pub_dir / "index.html").read_text(encoding="utf-8")
    assert "data-podcast-player" in index_html
    assert 'src="audio/2026-12-10.mp3"' in index_html
    assert "雙人真人感對談" in index_html
    assert "spk-a" in index_html

    daily_html = (pub_dir / "daily" / "2026-12-10.html").read_text(encoding="utf-8")
    assert 'src="../audio/2026-12-10.mp3"' in daily_html

    feed_files = build_public_feeds(str(out_dir), str(pub_dir), site_url="https://ai.example.org/")
    assert any(p.endswith("podcast.xml") for p in feed_files)
    pod_root = ET.fromstring((pub_dir / "podcast.xml").read_text(encoding="utf-8"))
    enclosure = pod_root.find("./channel/item/enclosure")
    assert enclosure is not None
    assert enclosure.attrib["url"] == "https://ai.example.org/audio/2026-12-10.mp3"
    assert enclosure.attrib["type"] == "audio/mpeg"


def test_prune_old_podcasts_handles_missing_dir(tmp_path):
    assert prune_old_podcasts(tmp_path / "none", keep_latest=5) == []
