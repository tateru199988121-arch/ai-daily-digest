"""每日通勤 AI Podcast 生成與網站播放器整合的離線測試。"""

import json
import xml.etree.ElementTree as ET

import pytest

from cli.podcast import (
    build_template_script,
    clean_script_for_tts,
    generate_podcast_for_issue,
    prune_old_podcasts,
)
from site_builder.build import build_site
from site_builder.feeds import build_public_feeds


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("離線測試不准連網")

    monkeypatch.setattr("socket.socket.connect", blocked)
    monkeypatch.setattr("socket.socket.connect_ex", blocked)


def test_clean_and_build_template_script():
    cleaned = clean_script_for_tts("## 標題 **重點** [音樂] https://example.com/a\n第二段")
    assert "##" not in cleaned
    assert "**" not in cleaned
    assert "[音樂]" not in cleaned
    assert "https://" not in cleaned
    assert "標題" in cleaned and "第二段" in cleaned

    issue = {
        "date": "2026-12-10",
        "entries": [
            {"title": "新模型發佈", "summary": "推論速度翻倍。", "url": "https://ex.com/1", "score": 9},
            {"title": "開源工具更新", "summary": "支援多代理協作。", "url": "https://ex.com/2", "score": 8},
        ],
        "top_urls": ["https://ex.com/1", "https://ex.com/2"],
        "keywords": ["Agent", "Gemini"],
        "learn": {"title": "實作 Agent 指南", "summary": "從零打造工具代理。"},
    }
    script = build_template_script(issue)
    assert "2026-12-10" in script
    assert "新模型發佈" in script
    assert "Agent" in script
    assert "實作 Agent 指南" in script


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

    # 預先放 2 個舊檔測清理
    podcast_dir.mkdir()
    for old_day in ("2026-12-01", "2026-12-02"):
        (podcast_dir / f"{old_day}.mp3").write_bytes(b"OLDMP3")
        (podcast_dir / f"{old_day}.json").write_text("{}", encoding="utf-8")

    def fake_tts(script, out_mp3, voice, rate):
        out_mp3.write_bytes(b"ID3FAKEAUDIO" * 10)

    mp3 = generate_podcast_for_issue(
        issue_path,
        podcast_dir,
        backend="template",
        keep_latest=2,
        tts_fn=fake_tts,
    )
    assert mp3.is_file()
    assert not (podcast_dir / "2026-12-01.mp3").exists()
    assert (podcast_dir / "2026-12-02.mp3").exists()

    # 網站建置應複製 audio/2026-12-10.mp3 並在首頁與日報頁渲染播放器
    generated = build_site(str(out_dir), str(pub_dir))
    assert (pub_dir / "audio" / "2026-12-10.mp3").is_file()
    assert any(p.endswith("audio/2026-12-10.mp3") for p in generated)

    index_html = (pub_dir / "index.html").read_text(encoding="utf-8")
    assert "data-podcast-player" in index_html
    assert 'src="audio/2026-12-10.mp3"' in index_html

    daily_html = (pub_dir / "daily" / "2026-12-10.html").read_text(encoding="utf-8")
    assert 'src="../audio/2026-12-10.mp3"' in daily_html

    # 公開 Feed 應多產出合法的 podcast.xml
    feed_files = build_public_feeds(str(out_dir), str(pub_dir), site_url="https://ai.example.org/")
    assert any(p.endswith("podcast.xml") for p in feed_files)
    pod_root = ET.fromstring((pub_dir / "podcast.xml").read_text(encoding="utf-8"))
    enclosure = pod_root.find("./channel/item/enclosure")
    assert enclosure is not None
    assert enclosure.attrib["url"] == "https://ai.example.org/audio/2026-12-10.mp3"
    assert enclosure.attrib["type"] == "audio/mpeg"


def test_prune_old_podcasts_handles_missing_dir(tmp_path):
    assert prune_old_podcasts(tmp_path / "none", keep_latest=5) == []
