import json
from datetime import date, datetime, timezone

import pytest

from core.digest_json import digest_to_dict
from core.models import DigestEntry, Item


def test_digest_json_fields_sorting_and_taiwan_time():
    """D：10分先於8分；8分中12時+08=04Z晚於03Z，完全同分同時維持輸入順序。
    因此輸入a,b,c,d,e→c,b,d,e,a；前三URL是c,b,d，生成時間23Z換台灣次日07時。
    """
    rows = []
    for name, score, when in [
        ("a", 8, "2026-12-08T03:00:00+00:00"),
        ("b", 8, "2026-12-08T12:00:00+08:00"),
        ("c", 10, "2026-12-08T01:00:00+00:00"),
        ("d", 8, "2026-12-08T04:00:00+00:00"),
        ("e", 8, "2026-12-08T04:00:00+00:00"),
    ]:
        item = Item("rss:openai", f"https://example.com/{name}", name, datetime.fromisoformat(when))
        entry = DigestEntry(f"中文{name}", f"摘要{name}", item.url, "新模型", score)
        rows.append((entry, item, ["Gemini"]))
    statuses = {"openai": {"count": 5, "error": None},
                "hn": {"count": 0, "error": "HTTPError: failed"}}
    result = digest_to_dict(date(2026, 12, 9), rows, ["Gemini", "agent"], rows[1][0],
                            statuses, datetime(2026, 12, 8, 23, tzinfo=timezone.utc))
    assert set(result) == {"date", "generated_at", "entries", "top_urls", "keywords", "learn", "sources"}
    assert result["date"] == "2026-12-09"
    assert result["generated_at"] == "2026-12-09T07:00:00+08:00"
    assert [entry["title"] for entry in result["entries"]] == ["中文c", "中文b", "中文d", "中文e", "中文a"]
    assert result["top_urls"] == ["https://example.com/c", "https://example.com/b", "https://example.com/d"]
    assert result["entries"][1] == {
        "title": "中文b", "summary": "摘要b", "url": "https://example.com/b", "category": "新模型",
        "score": 8, "source": "rss:openai", "published_at": "2026-12-08T12:00:00+08:00",
        "keywords": ["Gemini"], "related": [],
    }
    assert result["learn"] == {"title": "中文b", "summary": "摘要b", "url": "https://example.com/b",
                               "category": "新模型", "score": 8}
    assert result["keywords"] == ["Gemini", "agent"]
    assert result["sources"] == statuses
    assert json.loads(json.dumps(result, ensure_ascii=False)) == result
    assert [row[0].title for row in rows] == ["中文a", "中文b", "中文c", "中文d", "中文e"]


def test_empty_digest_and_naive_generated_at():
    result = digest_to_dict(date(2026, 12, 9), [], [], None, {},
                            datetime(2026, 12, 9, tzinfo=timezone.utc))
    assert result["entries"] == result["top_urls"] == result["keywords"] == []
    assert result["learn"] is None
    assert result["sources"] == {}
    with pytest.raises(ValueError, match="timezone"):
        digest_to_dict(date(2026, 12, 9), [], [], None, {}, datetime(2026, 12, 9))
