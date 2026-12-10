"""Hugging Face Daily Papers 的手寫資料測試。"""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

FIXTURE = Path(__file__).parent / "fixtures" / "round2_hf_papers.json"


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("離線測試不准連網")

    monkeypatch.setattr("socket.socket.connect", blocked)
    monkeypatch.setattr("socket.socket.connect_ex", blocked)


def test_parse_daily_papers_spec_fixture():
    """範例 4：12+3=15；第二筆缺組織與選填欄位用空字串/0；第三筆缺提交時間算 1。"""
    from sources.hf_papers import parse_daily_papers

    result = parse_daily_papers(json.loads(FIXTURE.read_text(encoding="utf-8")))
    assert len(result.items) == 2
    assert result.skipped == 1
    first, second = result.items
    assert (first.source, first.url, first.title, first.author) == (
        "hf_papers", "https://huggingface.co/papers/2612.00001",
        "A small neural model", "Fixture Research Lab",
    )
    assert first.engagement == 15
    assert first.text_excerpt == "A handwritten summary for this fixture."
    assert first.published_at == datetime(2026, 12, 8, tzinfo=timezone.utc)
    assert (second.author, second.text_excerpt, second.engagement) == ("", "", 0)
    assert second.url == "https://huggingface.co/papers/2612.00002"
    assert second.published_at == datetime(2026, 12, 8, 1, tzinfo=timezone.utc)


@pytest.mark.parametrize("missing", ["paper", "id", "title", "submittedOnDailyAt"])
def test_parse_daily_papers_missing_required_field(missing):
    """paper 或其三個必填欄位任一缺漏，都使唯一一筆略過，故 0 則、skipped=1。"""
    from sources.hf_papers import parse_daily_papers

    entry = {"paper": {"id": "2612.10000", "title": "AI paper",
                       "submittedOnDailyAt": "2026-12-08T00:00:00Z"}}
    if missing == "paper":
        del entry["paper"]
    else:
        del entry["paper"][missing]
    result = parse_daily_papers([entry])
    assert result.items == []
    assert result.skipped == 1


def test_parse_daily_papers_empty_payload():
    """空清單沒有論文也沒有壞資料，故 items=[]、skipped=0。"""
    from sources.hf_papers import parse_daily_papers

    result = parse_daily_papers([])
    assert result.items == []
    assert result.skipped == 0


def test_hf_fetch_single_call_and_inclusive_since():
    """只請求一次 limit=100；前一秒排除、同秒與後一秒保留；HF 不加 HN 的 AI 標題篩選。"""
    from sources.hf_papers import HfPapersSource

    calls = []

    def fake_get_json(url, params):
        calls.append((url, params))
        return [
            {"paper": {"id": "2612.20001", "title": "Old AI paper",
                       "submittedOnDailyAt": "2026-12-07T23:59:59Z"}},
            {"paper": {"id": "2612.20002", "title": "Rust 1.95 released",
                       "submittedOnDailyAt": "2026-12-08T00:00:00Z"}},
            {"paper": {"id": "2612.20003", "title": "New AI paper",
                       "submittedOnDailyAt": "2026-12-08T00:00:01Z"}},
        ]

    source = HfPapersSource(http_get_json=fake_get_json)
    items = source.fetch(datetime(2026, 12, 8, tzinfo=timezone.utc))
    assert source.name == "hf_papers"
    assert calls == [("https://huggingface.co/api/daily_papers", {"limit": 100})]
    assert [item.title for item in items] == ["Rust 1.95 released", "New AI paper"]
