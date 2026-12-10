"""Hacker News 解析與離線來源測試。"""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

FIXTURE = Path(__file__).parent / "fixtures" / "round2_hn.json"


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("離線測試不准連網")

    monkeypatch.setattr("socket.socket.connect", blocked)
    monkeypatch.setattr("socket.socket.connect_ex", blocked)


def test_parse_hn_spec_fixture():
    """範例 2：120+30=150；60+缺留言=60；10 分丟掉不算壞資料；缺 title 算 1。"""
    from sources.hn import parse_hn

    result = parse_hn(json.loads(FIXTURE.read_text(encoding="utf-8")))

    assert len(result.items) == 2
    assert result.skipped == 1
    first, second = result.items
    assert (first.source, first.title, first.url, first.author, first.engagement) == (
        "hn", "AI agent for handwritten tests", "https://example.com/ai-agent",
        "test_writer", 150,
    )
    assert first.published_at == datetime(2026, 12, 8, tzinfo=timezone.utc)
    assert (second.url, second.author, second.engagement) == (
        "https://news.ycombinator.com/item?id=999", "", 60,
    )
    assert second.published_at == datetime(2026, 12, 8, 1, tzinfo=timezone.utc)


def test_parse_hn_without_hits():
    """範例 2：沒有 hits 鍵代表沒有結果，不是壞資料，故 items=[]、skipped=0。"""
    from sources.hn import parse_hn

    result = parse_hn({"nbHits": 0})
    assert result.items == []
    assert result.skipped == 0


@pytest.mark.parametrize("missing", ["title", "created_at", "objectID"])
def test_parse_hn_missing_required_field(missing):
    """三個必填欄位各自缺一時，唯一一筆都應略過，故 0 則、skipped=1。"""
    from sources.hn import parse_hn

    hit = {"title": "AI story", "created_at": "2026-12-08T00:00:00Z",
           "objectID": "200", "points": 50}
    del hit[missing]
    result = parse_hn({"hits": [hit]})
    assert result.items == []
    assert result.skipped == 1


def test_parse_hn_empty_url_and_zero_metric_defaults():
    """空 url 用 objectID 回退；門檻設 0 可保留缺 points 的資料，0+0=0。"""
    from sources.hn import parse_hn

    result = parse_hn({"hits": [{
        "objectID": "zero", "title": "AI story", "url": "",
        "created_at": "2026-12-08T00:00:00Z",
    }]}, min_points=0)
    assert result.skipped == 0
    assert len(result.items) == 1
    assert result.items[0].url == "https://news.ycombinator.com/item?id=zero"
    assert result.items[0].engagement == 0


def test_hn_fetch_spec_call_and_filters():
    """範例 3：since 的 epoch 為 1796688000；恰好 50 分與同時間保留，Rust 與舊文排除。"""
    from sources.hn import HnSource

    calls = []

    def fake_get_json(url, params):
        calls.append((url, params))
        return {"hits": [
            {"objectID": "1", "title": "AI cutoff", "points": 50,
             "created_at": "2026-12-08T00:00:00Z"},
            {"objectID": "2", "title": "Rust 1.95 released", "points": 120,
             "created_at": "2026-12-08T01:00:00Z"},
            {"objectID": "3", "title": "Old GPT story", "points": 120,
             "created_at": "2026-12-07T23:59:59Z"},
            {"objectID": "4", "title": "Neural research", "points": 90,
             "created_at": "2026-12-08T02:00:00Z"},
            {"objectID": "5", "title": "AI low score", "points": 49,
             "created_at": "2026-12-08T03:00:00Z"},
        ]}

    source = HnSource(http_get_json=fake_get_json)
    items = source.fetch(datetime(2026, 12, 8, tzinfo=timezone.utc))
    assert source.name == "hn"
    assert calls == [("https://hn.algolia.com/api/v1/search_by_date", {
        "tags": "story", "numericFilters": "created_at_i>1796688000,points>=50",
        "hitsPerPage": 200,
    })]
    assert [item.title for item in items] == ["AI cutoff", "Neural research"]


def test_hn_fetch_custom_points_threshold():
    """門檻改 80，送出的 points>=80；79 分丟掉、恰好 80 分保留。"""
    from sources.hn import HnSource

    calls = []

    def fake_get_json(url, params):
        calls.append((url, params))
        return {"hits": [
            {"objectID": str(points), "title": f"AI score {points}",
             "points": points, "created_at": "2026-12-08T00:00:00Z"}
            for points in (79, 80)
        ]}

    items = HnSource(fake_get_json, min_points=80).fetch(
        datetime(2026, 12, 8, tzinfo=timezone.utc)
    )
    assert len(calls) == 1
    assert calls[0][1]["numericFilters"] == "created_at_i>1796688000,points>=80"
    assert [item.title for item in items] == ["AI score 80"]
