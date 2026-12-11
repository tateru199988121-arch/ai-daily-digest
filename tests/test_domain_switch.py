"""換網域到 aidailycast.com 的規格測試。

期望值取自 2026-12-11 切換前的線上節目來源：GUID 形如
https://tateru199988121-arch.github.io/ai-daily-digest/audio/2026-12-11.mp3
Apple 規定換 feed 網址時 GUID 不可改變、並用 itunes:new-feed-url 指向新網址。
"""
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

import pytest

from site_builder.feeds import build_public_feeds

ROOT = Path(__file__).resolve().parents[1]
OLD = "https://tateru199988121-arch.github.io/ai-daily-digest/"
NEW = "https://aidailycast.com/"
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
ATOM = "{http://www.w3.org/2005/Atom}"
FEEDS = {"podcast.xml": "", "podcast-ja.xml": "-ja", "podcast-ko.xml": "-ko", "podcast-en.xml": "-en"}


def _fixture_output(tmp_path: Path) -> Path:
    """固定假資料：正式 output/ 只保留最近幾天音檔，測試不可依賴它。"""
    out = tmp_path / "output"
    (out / "podcast").mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "tests/fixtures/site/2026-12-09.json", out / "2026-12-09.json")
    for suffix in FEEDS.values():
        (out / "podcast" / f"2026-12-11{suffix}.mp3").write_bytes(b"fake")
    return out


def _build(tmp_path: Path, site_url: str) -> Path:
    public = tmp_path / site_url.split("//")[1].split("/")[0]
    build_public_feeds(str(_fixture_output(tmp_path)), str(public), site_url=site_url)
    return public


def _channel(public: Path, name: str):
    return ET.parse(public / name).getroot().find("channel")


@pytest.mark.parametrize("name,suffix", FEEDS.items())
def test_podcast_guid_keeps_old_value(tmp_path, name, suffix):
    items = _channel(_build(tmp_path, NEW), name).findall("item")
    assert items
    for item in items:
        file_name = item.find("enclosure").get("url").rsplit("/", 1)[1]
        assert item.findtext("guid") == f"{OLD}audio/{file_name}"
        assert item.find("guid").get("isPermaLink") == "true"
    assert f"{OLD}audio/2026-12-11{suffix}.mp3" in [i.findtext("guid") for i in items]


@pytest.mark.parametrize("name", FEEDS)
def test_podcast_urls_move_to_new_domain(tmp_path, name):
    channel = _channel(_build(tmp_path, NEW), name)
    assert channel.findtext(f"{ITUNES}new-feed-url") == NEW + name
    assert channel.find(f"{ATOM}link").get("href") == NEW + name
    assert channel.findtext("link") == NEW
    assert channel.find(f"{ITUNES}image").get("href").startswith(NEW + "assets/")
    for item in channel.findall("item"):
        assert item.find("enclosure").get("url").startswith(NEW + "audio/")
        assert item.findtext("link").startswith(NEW + "daily/")


def test_daily_rss_guid_keeps_old_value(tmp_path):
    items = _channel(_build(tmp_path, NEW), "daily.xml").findall("item")
    assert items
    for item in items:
        link = item.findtext("link")
        assert link.startswith(NEW)
        assert item.findtext("guid") == OLD + link[len(NEW):]


def test_cname_written_only_for_custom_domain(tmp_path):
    assert (_build(tmp_path, NEW) / "CNAME").read_text(encoding="utf-8").strip() == "aidailycast.com"
    assert not (_build(tmp_path, OLD) / "CNAME").exists()
    assert not (_build(tmp_path, "https://ai-daily.example.com/") / "CNAME").exists()


@pytest.mark.parametrize("name", FEEDS)
def test_old_url_build_unchanged(tmp_path, name):
    channel = _channel(_build(tmp_path, OLD), name)
    assert channel.find(f"{ITUNES}new-feed-url") is None
    for item in channel.findall("item"):
        assert item.findtext("guid") == item.find("enclosure").get("url")


@pytest.mark.parametrize("path", [".github/workflows/auto-update.yml", "docs/auto-update.workflow.yml"])
def test_workflow_uses_new_site_url(path):
    text = (ROOT / path).read_text(encoding="utf-8")
    assert f'SITE_URL: "{NEW}"' in text
    assert OLD not in text


def test_readme_points_to_new_domain():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert NEW in text and OLD not in text
