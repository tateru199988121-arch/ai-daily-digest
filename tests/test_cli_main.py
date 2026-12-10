"""不連網的 CLI、日報抽出介面與來源錯誤整合測試。"""

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("離線測試不准連網")

    monkeypatch.setattr("socket.socket.connect", blocked)
    monkeypatch.setattr("socket.socket.connect_ex", blocked)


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


def _patch_sources(monkeypatch, sources):
    import cli.digest as digest

    calls = []

    def fake_build_sources(http_get_text, http_get_json):
        calls.append((http_get_text, http_get_json))
        return sources

    monkeypatch.setattr(digest, "build_sources", fake_build_sources)
    return digest, calls


def test_main_writes_dated_digest_and_reports_counts(monkeypatch, tmp_path, capsys):
    """範例 9：指定 12-09 與新目錄 → 回傳 0、同名 md；窗起點手算為 12-07 23Z。"""
    from core.models import Item
    from sources import http

    item = Item("s1", "https://example.com/cli", "AI CLI headline",
                datetime(2026, 12, 8, 10, tzinfo=timezone.utc), engagement=7)
    sources = [FakeSource("s1", [item]), FakeSource("empty")]
    digest, build_calls = _patch_sources(monkeypatch, sources)
    out = tmp_path / "nested" / "daily"

    assert digest.main(["--date", "2026-12-09", "--out", str(out)]) == 0
    output = out / "2026-12-09.md"
    markdown = output.read_text(encoding="utf-8")
    assert markdown.startswith("# AI 每日日報 2026-12-09")
    assert "AI CLI headline" in markdown
    assert "https://example.com/cli" in markdown
    assert "（今天沒有明顯上升的關鍵字）" in markdown
    assert build_calls == [(http.get_text, http.get_json)]
    assert [source.calls for source in sources] == [
        [datetime(2026, 12, 7, 23, tzinfo=timezone.utc)],
        [datetime(2026, 12, 7, 23, tzinfo=timezone.utc)],
    ]
    captured = capsys.readouterr()
    assert any("s1" in line and "1" in line for line in captured.out.splitlines())
    assert any("empty" in line and "0" in line for line in captured.out.splitlines())
    assert str(output) in captured.out


def test_main_all_twelve_sources_fail(monkeypatch, tmp_path, capsys):
    """範例 9：12 個來源全部 RuntimeError，沒有成功來源，故回傳 1 並印出各來源錯誤。"""
    sources = [FakeSource(f"broken_{i:02d}", error=RuntimeError("boom")) for i in range(12)]
    digest, build_calls = _patch_sources(monkeypatch, sources)

    assert digest.main(["--date", "2026-12-09", "--out", str(tmp_path)]) == 1
    assert len(build_calls) == 1
    assert all(source.calls == [datetime(2026, 12, 7, 23, tzinfo=timezone.utc)] for source in sources)
    captured = capsys.readouterr()
    lines = (captured.out + captured.err).splitlines()
    for source in sources:
        assert any(source.name in line and "boom" in line for line in lines)


def test_main_partial_failure_still_succeeds(monkeypatch, tmp_path, capsys):
    """僅 1/12 失敗不是全部失敗；其餘成功空回應仍產日報、回傳 0，印錯誤和各來源則數。"""
    sources = [FakeSource("bad", error=RuntimeError("boom"))]
    sources.extend(FakeSource(f"ok_{i:02d}") for i in range(11))
    digest, _ = _patch_sources(monkeypatch, sources)

    assert digest.main(["--date", "2026-12-09", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "2026-12-09.md").read_text(encoding="utf-8").startswith(
        "# AI 每日日報 2026-12-09"
    )
    captured = capsys.readouterr()
    lines = (captured.out + captured.err).splitlines()
    assert any("bad" in line and "boom" in line for line in lines)
    for source in sources[1:]:
        assert any(source.name in line and "0" in line for line in captured.out.splitlines())


def test_main_defaults_to_taiwan_today_and_output(monkeypatch, tmp_path):
    """未給參數 → 台灣今天與 output/日期.md；前後讀時允許恰好跨午夜的兩個日期。"""
    source = FakeSource("empty")
    digest, _ = _patch_sources(monkeypatch, [source])
    monkeypatch.chdir(tmp_path)
    before = datetime.now(ZoneInfo("Asia/Taipei")).date()
    assert digest.main([]) == 0
    after = datetime.now(ZoneInfo("Asia/Taipei")).date()
    files = list((tmp_path / "output").glob("*.md"))
    assert len(files) == 1
    assert files[0].stem in {before.isoformat(), after.isoformat()}
    assert files[0].read_text(encoding="utf-8").startswith(f"# AI 每日日報 {files[0].stem}")


def test_digest_from_items_dedupes_filters_and_summarizes():
    """12-09 窗為 [12-07 23Z,12-08 23Z)；重複留早文，右界與窗外排除，3 次 AI → 上升。"""
    from cli.digest import digest_from_items
    from core.models import DigestEntry, Item

    start = datetime(2026, 12, 7, 23, tzinfo=timezone.utc)
    items = [
        Item("s1", "https://example.com/a", "A original", start, engagement=9),
        Item("s2", "https://example.com/a?utm_source=hn", "A duplicate",
             datetime(2026, 12, 8, 1, tzinfo=timezone.utc), engagement=99),
        Item("s1", "https://example.com/b", "B",
             datetime(2026, 12, 8, 10, tzinfo=timezone.utc), engagement=8),
        Item("s1", "https://example.com/c", "C",
             datetime(2026, 12, 8, 22, 59, 59, tzinfo=timezone.utc), engagement=7),
        Item("s1", "https://example.com/old", "Old",
             datetime(2026, 12, 7, 22, 59, 59, tzinfo=timezone.utc)),
        Item("s1", "https://example.com/next", "Next",
             datetime(2026, 12, 8, 23, tzinfo=timezone.utc)),
    ]
    summarized = []
    extracted = []
    learning_inputs = []

    class Summarizer:
        def summarize(self, item):
            summarized.append(item.title)
            return DigestEntry(item.title, f"摘要 {item.title}", item.url, "研究", item.engagement)

        def extract_keywords(self, item):
            extracted.append(item.title)
            return ["AI", "AI"]

        def pick_learning(self, entries):
            learning_inputs.append([entry.title for entry in entries])
            return None

    markdown = digest_from_items(date(2026, 12, 9), items, Summarizer(), {})
    assert summarized == ["A original", "B", "C"]
    assert extracted == ["A original", "B", "C"]
    assert learning_inputs == [["A original", "B", "C"]]
    assert markdown.startswith("# AI 每日日報 2026-12-09")
    for url in ("https://example.com/a", "https://example.com/b", "https://example.com/c"):
        assert markdown.count(url) == 1
    for absent in ("A duplicate", "utm_source", "https://example.com/old", "https://example.com/next"):
        assert absent not in markdown
    assert "AI" in markdown.split("## 📈 今日關鍵字", 1)[1].split("## 🎓", 1)[0]
    assert "（今天沒有推薦）" in markdown


def test_build_digest_isolates_source_failure():
    """build_digest 需先 collect；中間來源 boom 不阻斷末來源，兩筆窗內消息都進日報。"""
    from cli.digest import build_digest
    from core.models import Item
    from llm.summarizer import FakeSummarizer

    published = datetime(2026, 12, 8, 10, tzinfo=timezone.utc)
    sources = [
        FakeSource("first", [Item("first", "https://example.com/first", "First", published)]),
        FakeSource("broken", error=RuntimeError("boom")),
        FakeSource("last", [Item("last", "https://example.com/last", "Last", published)]),
    ]
    markdown = build_digest(date(2026, 12, 9), sources, FakeSummarizer(), {})
    assert "https://example.com/first" in markdown
    assert "https://example.com/last" in markdown
    assert all(source.calls == [datetime(2026, 12, 7, 23, tzinfo=timezone.utc)] for source in sources)
