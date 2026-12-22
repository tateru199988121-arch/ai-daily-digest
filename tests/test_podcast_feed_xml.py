"""四語 podcast RSS 必須 well-formed，且 channel 下恰有一個合法 lastBuildDate。

依據：RSS 2.0 規格 channel 的 lastBuildDate 為 RFC 2822 日期；
channel 直接子節點之間不得有散落文字（只允許空白）。
"""
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import pytest

from site_builder.feeds import PODCAST_FEED_SPECS, _render_podcast_feeds


@pytest.fixture
def rendered(tmp_path):
    pod = tmp_path / "podcast"
    pod.mkdir()
    for spec in PODCAST_FEED_SPECS.values():
        (pod / f"2026-01-02{spec['suffix']}.mp3").write_bytes(b"x" * 10)
    return dict(_render_podcast_feeds(tmp_path, "https://aidailycast.com/"))


def test_four_feeds_rendered(rendered):
    assert set(rendered) == {s["filename"] for s in PODCAST_FEED_SPECS.values()}
    assert len(rendered) == 4


def test_last_build_date_single_and_valid(rendered):
    for name, xml in rendered.items():
        channel = ET.fromstring(xml).find("channel")
        assert channel is not None, name
        nodes = channel.findall("lastBuildDate")
        assert len(nodes) == 1, name
        assert nodes[0].text and parsedate_to_datetime(nodes[0].text), name


def test_no_stray_text_in_channel(rendered):
    for name, xml in rendered.items():
        channel = ET.fromstring(xml).find("channel")
        assert (channel.text or "").strip() == "", name
        for child in channel:
            assert (child.tail or "").strip() == "", (name, child.tag)
