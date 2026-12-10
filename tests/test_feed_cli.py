"""第 5 輪 C：離線快訊更新與失敗時保留原檔。"""

import json
from datetime import datetime

import pytest

from core.analysis import Analysis
from core.models import DigestEntry, Item


NOW = datetime.fromisoformat("2026-12-09T07:00:00+08:00")
START = datetime.fromisoformat("2026-12-08T07:00:00+08:00")


class FakeSource:
    def __init__(self, name, items=(), error=None):
        self.name = name
        self.items = list(items)
        self.error = error
        self.calls = []

    def fetch(self, since):
        self.calls.append(since)
        if self.error is not None:
            raise self.error
        return self.items


class FakeSummarizer:
    def __init__(self, error=None):
        self.error = error
        self.calls = []

    def analyze(self, items):
        self.calls.append(list(items))
        if self.error is not None:
            raise self.error
        analyses = [
            Analysis(
                DigestEntry("C 的中文標題", "C 的中文摘要", item.url, "研究", 7),
                ["AI"],
            )
            for item in items
        ]
        return analyses, None


@pytest.fixture(autouse=True)
def deny_external_calls(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("第 5 輪測試不准連網或呼叫真 agy")

    monkeypatch.setattr("socket.socket.connect", denied)
    monkeypatch.setattr("socket.socket.connect_ex", denied)
    monkeypatch.setattr("llm.agy.subprocess.run", denied)


@pytest.fixture
def feed_case(tmp_path):
    path = tmp_path / "output" / "feed" / "feed.json"
    path.parent.mkdir(parents=True)
    existing = {
        "title": "A", "summary": "既有中文摘要", "url": "https://ex.com/a",
        "category": "研究", "score": 5, "source": "hn",
        "published_at": "2026-12-09T05:00:00+08:00", "keywords": [], "related": [],
    }
    path.write_text(json.dumps({
        "updated_at": "2026-12-09T06:30:00+08:00",
        "entries": [existing], "sources": {},
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    a = Item("hn", "https://www.ex.com/a?utm_source=x", "a", datetime.fromisoformat("2026-12-09T05:00:00+08:00"))
    c = Item("hn", "https://ex.com/c", "c", datetime.fromisoformat("2026-12-09T06:40:00+08:00"))
    return path, existing, a, c


def test_c1_analyzes_only_new_item_once(feed_case):
    """依據：規格第 5 輪 C1；手算：a canonical 等於 A，僅 c 新增 1 則；06:40 比 05:00 新，中文 C 排 A 前。"""
    from cli.feed import update_feed

    path, existing, a, c = feed_case
    source = FakeSource("hn", [a, c])
    summarizer = FakeSummarizer()

    assert update_feed(NOW, [source], summarizer, path) == 1

    data = json.loads(path.read_text(encoding="utf-8"))
    assert summarizer.calls == [[c]]
    assert source.calls == [START]
    assert [entry["title"] for entry in data["entries"]] == ["C 的中文標題", "A"]
    assert data["entries"][1] == existing
    assert data["updated_at"] == "2026-12-09T07:00:00+08:00"


def test_c2_no_new_items_does_not_analyze(feed_case):
    """依據：規格第 5 輪 C2；手算：唯一 a 已有，新增數 0、分析次數 0，但 updated_at 從 06:30 更新到 07:00。"""
    from cli.feed import update_feed

    path, existing, a, _ = feed_case
    source = FakeSource("hn", [a])
    summarizer = FakeSummarizer()

    assert update_feed(NOW, [source], summarizer, path) == 0

    data = json.loads(path.read_text(encoding="utf-8"))
    assert summarizer.calls == []
    assert data["entries"] == [existing]
    assert data["updated_at"] == "2026-12-09T07:00:00+08:00"


def test_c3_analysis_error_propagates_without_changing_bytes(feed_case):
    """依據：規格第 5 輪 C3；手算：c 需摘要而 analyze 拋 RuntimeError，例外外傳，原檔每個 byte 皆保留。"""
    from cli.feed import update_feed

    path, _, a, c = feed_case
    original = path.read_bytes()
    summarizer = FakeSummarizer(error=RuntimeError("摘要失敗"))

    with pytest.raises(RuntimeError, match="摘要失敗"):
        update_feed(NOW, [FakeSource("hn", [a, c])], summarizer, path)

    assert summarizer.calls == [[c]]
    assert path.read_bytes() == original


def test_c4_source_error_does_not_block_other_sources(feed_case):
    """依據：規格第 5 輪 C4；手算：壞來源抓取失敗計 0 並記字串錯誤；hn 的 c 仍分析、寫入 1 則。"""
    from cli.feed import update_feed

    path, _, a, c = feed_case
    broken = FakeSource("壞來源", error=RuntimeError("來源失敗"))
    healthy = FakeSource("hn", [a, c])
    summarizer = FakeSummarizer()

    assert update_feed(NOW, [broken, healthy], summarizer, path) == 1

    data = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(data["sources"]["壞來源"]["error"], str)
    assert data["sources"]["壞來源"]["count"] == 0
    assert data["sources"]["hn"] == {"count": 2, "error": None}
    assert summarizer.calls == [[c]]
    assert [entry["title"] for entry in data["entries"]] == ["C 的中文標題", "A"]


def test_invalid_json_raises_value_error_without_changing_bytes(feed_case):
    """依據：規格第 5 輪 C（流程 1，未編號）；手算：缺右括號無法解析 JSON，先拋 ValueError，原 bytes 不變。"""
    from cli.feed import update_feed

    path, _, _, c = feed_case
    original = b'{"entries": [\r\n'
    path.write_bytes(original)
    source = FakeSource("hn", [c])
    summarizer = FakeSummarizer()

    with pytest.raises(ValueError):
        update_feed(NOW, [source], summarizer, path)

    assert path.read_bytes() == original
    assert source.calls == []
    assert summarizer.calls == []
