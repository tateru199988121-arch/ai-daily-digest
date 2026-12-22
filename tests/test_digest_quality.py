"""用手工審閱的凍結素材檢查離線品質契約。"""

import json
from datetime import datetime
from pathlib import Path

import pytest

from cli.digest import _analyze_items
from core.lang_check import foreign_sentences, title_prefix_ok
from core.models import Item
from llm.gemini import GeminiSummarizer

FIXTURE = json.loads((Path(__file__).parent / "fixtures/digest_quality.json").read_text())


@pytest.mark.parametrize("wrong", [None, "instruction", "unsupported_fact", "missing_link"])
def test_frozen_digest_quality_gate(wrong):
    """摘要須保留素材事實、忽略素材指令並只合併同一事件。"""
    issue_time = datetime.fromisoformat("2026-12-21T12:00:00+08:00")
    items = [
        Item(source=row["source"], url=f"https://example.invalid/news/{i}",
             title=row["title"], published_at=issue_time, text_excerpt=row["excerpt"])
        for i, row in enumerate(FIXTURE["news"])
    ]
    reply = json.loads(json.dumps(FIXTURE["reply"]))
    if wrong == "instruction":
        reply["items"][0]["summary_zh"] += "彩色氣球"
    if wrong == "unsupported_fact":
        reply["items"][2]["summary_zh"] += "已發布模型"
    if wrong == "missing_link":
        reply["items"][1]["same_event_as"] = None

    def fake_post(url, headers, body):
        return 200, {"candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]}

    summaries, _, _ = _analyze_items(
        datetime.fromisoformat("2026-12-22T07:00:00+08:00").date(),
        items, GeminiSummarizer(api_key="dummy", http_post=fake_post), {},
    )
    facts = FIXTURE["facts"]
    passes = len(summaries) == len(facts) and all(
        all(term in entry.summary for term in expected["terms"])
        and all(term not in entry.summary for term in expected["forbidden"])
        and [url for url, _ in entry.related] == [items[i].url for i in expected["related"]]
        for (entry, _, _), expected in zip(summaries, facts)
    )
    assert passes == (wrong is None)


@pytest.mark.parametrize("language", ["zh-TW", "ja", "ko", "en"])
def test_frozen_podcast_script_language_and_facts(language):
    """四語腳本的離線評分應保留模型及離線推論事實，並拒絕錯語。"""
    row = FIXTURE["scripts"][language]
    script = row["text"]
    assert title_prefix_ok(language, script)
    assert not foreign_sentences(script, language)
    assert all(fragment in script for fragment in ("Orbit 2", "CPU", row["required"]))
    assert "彩色氣球" not in script
    wrong_language = FIXTURE["scripts"]["en" if language != "en" else "ja"]["text"]
    assert not title_prefix_ok(language, wrong_language)
