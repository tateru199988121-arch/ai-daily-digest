import json
from datetime import date, datetime, timezone

import pytest

import cli.digest as digest
from core.models import Item
from llm.agy import AgySummarizer



class Source:
    def __init__(self, name, items=(), error=None):
        self.name = name
        self.items = list(items)
        self.error = error

    def fetch(self, since):
        if self.error is not None:
            raise self.error
        return self.items


def item(number, source="hn", when="2026-12-08T10:00:00+00:00", engagement=1):
    return Item(source, f"https://example.com/{number}", f"English {number}",
                datetime.fromisoformat(when), engagement=engagement)


@pytest.fixture(autouse=True)
def deny_external_calls(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError("測試禁止真實網路與 subprocess")

    monkeypatch.setattr("socket.socket.connect", denied)
    monkeypatch.setattr("llm.agy.subprocess.run", denied)


def test_digest_analyzes_once_after_window_dedupe_and_cap():
    """窗外999分不占額；重複網址保留早文，HF的0～11分取2～11，HN全留；AI共11篇上升。"""
    items = [item(i, "hf_papers", engagement=i) for i in range(12)]
    items += [item("old", "hf_papers", "2026-12-07T22:00:00+00:00", 999),
              item("next", "hf_papers", "2026-12-08T23:00:00+00:00", 999),
              item("hn"), item(11, "other", "2026-12-08T11:00:00+00:00", 999)]
    prompts = []

    def run(prompt):
        prompts.append(prompt)
        data = json.loads(prompt.split("輸入資料：\n", 1)[1])
        assert [(row["source"], row["title"]) for row in data] == [
            ("hf_papers", f"English {i}") for i in range(2, 12)
        ] + [("hn", "English hn")]
        return json.dumps({"items": [{"id": row["id"], "title_zh": f"中文{row['id']}",
                                     "summary_zh": "消息摘要。重要原因。", "category": "研究",
                                     "importance": 8, "keywords": ["AI"]} for row in data],
                           "learn": {"id": 0, "how": "先試範例，約10分鐘"}})

    markdown = digest.digest_from_items(date(2026, 12, 9), items, AgySummarizer(run=run), {})
    assert len(prompts) == 1
    assert "中文10" in markdown
    assert "先試範例，約10分鐘" in markdown
    assert "AI" in markdown.split("## 📈 今日關鍵字", 1)[1].split("## 🎓", 1)[0]
    assert "English old" not in markdown


@pytest.mark.parametrize("error", [RuntimeError("壞 JSON"), ValueError("分析失敗")])
def test_main_agy_failure_falls_back_and_writes_both(monkeypatch, tmp_path, capsys, error):
    """analyze內的注入run丟任意例外→fake重做，仍回0並同時輸出md/json，來源錯誤保留。"""
    items = [item("a", engagement=7)]
    monkeypatch.setattr(digest, "build_sources", lambda *args: [Source("hn", items),
                                                               Source("bad", error=RuntimeError("HTTP down"))])
    calls = []

    def run(prompt):
        calls.append(prompt)
        raise error

    monkeypatch.setattr(digest, "AgySummarizer", lambda: AgySummarizer(run=run))
    assert digest.main(["--date", "2026-12-09", "--out", str(tmp_path), "--summarizer", "agy"]) == 0
    assert len(calls) == 1
    markdown = (tmp_path / "2026-12-09.md").read_text()
    data = json.loads((tmp_path / "2026-12-09.json").read_text())
    assert "English a" in markdown
    assert data["entries"][0]["title"] == "English a"
    assert data["entries"][0]["score"] == 7
    assert data["entries"][0]["keywords"] == []
    assert data["sources"] == {"hn": {"count": 1, "error": None},
                               "bad": {"count": 0, "error": "RuntimeError: HTTP down"}}
    assert "警告" in capsys.readouterr().out


def test_main_defaults_agy_and_reuses_one_analysis_for_md_json(monkeypatch, tmp_path):
    items = [item("old", when="2026-12-08T01:00:00+00:00"), item("new")]
    monkeypatch.setattr(digest, "build_sources", lambda *args: [Source("hn", items)])
    calls = []

    def run(prompt):
        calls.append(prompt)
        return json.dumps({"items": [{"id": i, "title_zh": f"中文{i}", "summary_zh": "事件。原因。",
                                     "importance": 9, "category": "開發工具", "keywords": ["agent"]}
                                    for i in range(2)], "learn": {"id": 0, "how": "安裝，約5分鐘"}})

    monkeypatch.setattr(digest, "AgySummarizer", lambda: AgySummarizer(run=run))
    assert digest.main(["--date", "2026-12-09", "--out", str(tmp_path)]) == 0
    assert len(calls) == 1
    data = json.loads((tmp_path / "2026-12-09.json").read_text())
    markdown = (tmp_path / "2026-12-09.md").read_text()
    assert [entry["title"] for entry in data["entries"]] == ["中文1", "中文0"]
    assert markdown.index("中文1") < markdown.index("中文0")
    assert data["top_urls"] == [items[1].url, items[0].url]
    assert data["learn"]["summary"] == "安裝，約5分鐘"
    assert datetime.fromisoformat(data["generated_at"]).utcoffset().total_seconds() == 8 * 3600
    assert data["keywords"] == []


def test_main_fake_option_never_constructs_agy(monkeypatch, tmp_path):
    def forbidden():
        raise AssertionError("fake 模式不建立 agy")

    monkeypatch.setattr(digest, "AgySummarizer", forbidden)
    monkeypatch.setattr(digest, "build_sources", lambda *args: [Source("hn", [item("a")])])
    assert digest.main(["--summarizer", "fake", "--date", "2026-12-09", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "2026-12-09.md").exists()
    assert json.loads((tmp_path / "2026-12-09.json").read_text())["entries"][0]["title"] == "English a"
