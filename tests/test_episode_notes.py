import json
import xml.etree.ElementTree as ET

import pytest

from core.lang_check import foreign_sentences
from site_builder.feeds import _render_podcast_feeds


@pytest.fixture
def descriptions(tmp_path):
    folder = tmp_path / "podcast"
    folder.mkdir()
    for suffix in ("", "-ja", "-ko", "-en"):
        (folder / f"2026-12-21{suffix}.mp3").touch()
    (folder / "2026-12-20.mp3").touch()
    (folder / "2026-12-20-ja.json").write_text(json.dumps({
        "audio_url": "https://example.org/ja.mp3", "bytes": 123,
    }))
    (folder / "2026-12-19.mp3").touch()
    issue = {
        "learn": {"title": "Anthropic發布受Rust啟發的程式語言", "summary": "今天來學習形式化驗證",
                  "url": "https://example.org/learn"},
        "entries": [
            {"title": "最新程式語言發布", "url": "https://example.org/news",
             "title_ja": "新しい言語が登場", "title_ko": "새 언어 출시", "original_title": "New language"},
            {"title": "短標題", "url": "https://example.org/short"},
        ],
    }
    for day in (19, 20, 21):
        (tmp_path / f"2026-12-{day}.json").write_text(json.dumps({**issue, "date": f"2026-12-{day}"}))
    return {
        name: [item.findtext("description") for item in ET.fromstring(xml).findall("channel/item")]
        for name, xml in _render_podcast_feeds(tmp_path, "http://example.org/site/")
    }


@pytest.mark.parametrize("suffix,heading,names", [
    ("", "其他語言收聽", {"ja": "日文", "ko": "韓文", "en": "英文"}),
    ("-ja", "他の言語で聴く", {"zh-TW": "中国語", "ko": "韓国語", "en": "英語"}),
    ("-ko", "다른 언어로 듣기", {"zh-TW": "중국어", "ja": "일본어", "en": "영어"}),
    ("-en", "Listen in other languages", {"zh-TW": "Chinese", "ja": "Japanese", "ko": "Korean"}),
])
def test_other_languages_at_end(descriptions, suffix, heading, names):
    notes = descriptions[f"podcast{suffix}.xml"][0]
    assert notes.splitlines()[-4:] == [
        heading, *(f"{name} https://example.org/site/daily/2026-12-21.html?lang={code}"
                   for code, name in names.items()),
    ]


def test_only_available_languages(descriptions):
    _, partial, single = descriptions["podcast.xml"]
    assert partial.splitlines()[-2:] == [
        "其他語言收聽", "日文 https://example.org/site/daily/2026-12-20.html?lang=ja",
    ]
    assert "其他語言收聽" not in single
    assert "今天來學習形式化驗證" in single


@pytest.mark.parametrize("lang,title", [("ja", "新しい言語が登場"), ("ko", "새 언어 출시"), ("en", "New language")])
def test_localized_notes(descriptions, lang, title):
    notes = descriptions[f"podcast-{lang}.xml"][0]
    assert not foreign_sentences(notes, lang)
    assert "短標題" not in notes
    assert title in notes
    assert "https://example.org/learn" in notes
    assert "https://example.org/short" in notes
