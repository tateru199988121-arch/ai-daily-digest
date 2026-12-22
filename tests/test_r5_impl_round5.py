"""第 5 輪實作自我驗證測試（對應 docs/介面規格-第5輪.md A–F）。"""

import json
import plistlib
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

import cli.feed as feed_cli
import cli.schedule_plist as schedule_plist_cli
import cli.update as update_cli
from core.analysis import Analysis
from core.feed import (
    COLLECT_SPAN,
    FEED_CAPS,
    RETENTION,
    entry_to_dict,
    feed_window,
    merge_feed,
    select_new,
)
from core.models import DigestEntry, Item
from core.schedule import DAILY_HOUR, daily_due
from llm.agy import AgySummarizer
from site_builder.build import build_site

TZ_TW = timezone(timedelta(hours=8))


@pytest.fixture(autouse=True)
def deny_network_and_real_agy(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("測試禁止真實網路與真 agy 呼叫")

    monkeypatch.setattr("socket.socket.connect", blocked)
    monkeypatch.setattr("socket.socket.connect_ex", blocked)
    monkeypatch.setattr("llm.agy.AgySummarizer._run", blocked)


class StubSource:
    def __init__(self, name: str, items=(), error=None):
        self.name = name
        self.items = list(items)
        self.error = error
        self.calls: list[datetime] = []

    def fetch(self, since: datetime):
        self.calls.append(since)
        if self.error is not None:
            raise self.error
        return self.items


class StubAnalyzer:
    def __init__(self, error: Exception | None = None):
        self.error = error
        self.calls: list[list[Item]] = []

    def analyze(self, items: list[Item]):
        self.calls.append(list(items))
        if self.error is not None:
            raise self.error
        analyses = [
            Analysis(
                entry=DigestEntry(
                    title=f"中文：{item.title}",
                    summary=f"摘要：{item.title}",
                    url=item.url,
                    category="新模型",
                    score=7,
                ),
                keywords=["AI"],
            )
            for item in items
        ]
        return analyses, None


# --- A. core/schedule.py ---


@pytest.mark.parametrize(
    ("now", "existing", "expected"),
    [
        (datetime(2026, 12, 9, 6, 59, 59, tzinfo=TZ_TW), set(), None),
        (datetime(2026, 12, 9, 7, 0, 0, tzinfo=TZ_TW), set(), date(2026, 12, 9)),
        (
            datetime(2026, 12, 9, 7, 0, 0, tzinfo=TZ_TW),
            {date(2026, 12, 9)},
            None,
        ),
        (
            datetime(2026, 12, 8, 23, 30, 0, tzinfo=timezone.utc),
            {date(2026, 12, 8)},
            date(2026, 12, 9),
        ),
        (datetime(2026, 12, 8, 22, 59, 0, tzinfo=timezone.utc), set(), None),
    ],
)
def test_daily_due_cases(now, existing, expected):
    assert DAILY_HOUR == 7
    assert daily_due(now, existing) == expected


def test_daily_due_naive_raises():
    with pytest.raises(ValueError, match="timezone"):
        daily_due(datetime(2026, 12, 9, 8, 0), set())


# --- B. core/feed.py ---


def test_feed_window_and_naive():
    assert COLLECT_SPAN == timedelta(hours=24)
    assert RETENTION == timedelta(hours=72)
    assert FEED_CAPS == {"hf_papers": 10}

    now = datetime(2026, 12, 9, 7, 0, tzinfo=TZ_TW)
    assert feed_window(now) == (
        datetime(2026, 12, 8, 7, 0, tzinfo=TZ_TW),
        datetime(2026, 12, 9, 7, 0, tzinfo=TZ_TW),
    )
    with pytest.raises(ValueError, match="timezone"):
        feed_window(datetime(2026, 12, 9, 7, 0))


def test_select_new_b2():
    now = datetime(2026, 12, 9, 7, 0, tzinfo=TZ_TW)
    existing_urls = {"https://ex.com/a"}
    item_a = Item(
        "hn",
        "https://www.ex.com/a?utm_source=x",
        "a",
        datetime(2026, 12, 9, 5, 0, tzinfo=TZ_TW),
    )
    item_c = Item(
        "hn",
        "https://ex.com/c",
        "c",
        datetime(2026, 12, 9, 6, 40, tzinfo=TZ_TW),
    )
    item_d = Item(
        "hn",
        "https://ex.com/d",
        "d",
        datetime(2026, 12, 8, 6, 59, 59, tzinfo=TZ_TW),
    )
    item_e = Item(
        "hn",
        "https://ex.com/e",
        "e",
        datetime(2026, 12, 8, 7, 0, 0, tzinfo=TZ_TW),
    )
    item_f = Item(
        "hn",
        "https://ex.com/f",
        "f",
        datetime(2026, 12, 9, 7, 0, 0, tzinfo=TZ_TW),
    )

    result = select_new(
        [item_a, item_c, item_d, item_e, item_f], existing_urls, now
    )
    assert [it.title for it in result] == ["e", "c"]


def test_select_new_b3_hf_papers_cap():
    now = datetime(2026, 12, 9, 7, 0, tzinfo=TZ_TW)
    items = [
        Item(
            "hf_papers",
            f"https://huggingface.co/papers/{i}",
            f"paper-{i}",
            datetime(2026, 12, 9, 1, i, tzinfo=TZ_TW),
            engagement=i,
        )
        for i in range(1, 13)
    ]
    result = select_new(items, set(), now)
    assert len(result) == 10
    assert [it.engagement for it in result] == list(range(3, 13))


def test_entry_to_dict_fields():
    item = Item(
        "rss:openai",
        "https://ex.com/1",
        "orig",
        datetime(2026, 12, 9, 6, 0, tzinfo=TZ_TW),
    )
    entry = DigestEntry(
        title="中文標題",
        summary="中文摘要",
        url="https://ex.com/1",
        category="新模型",
        score=9,
        related=(("https://hn.example/1", "hn"),),
    )
    assert entry_to_dict(entry, item, ["Agent", "LLM"]) == {
        "title": "中文標題",
        "summary": "中文摘要",
        "url": "https://ex.com/1",
        "category": "新模型",
        "score": 9,
        "source": "rss:openai",
        "published_at": "2026-12-09T06:00:00+08:00",
        "keywords": ["Agent", "LLM"],
        "related": [{"url": "https://hn.example/1", "source": "hn"}],
    }


def test_merge_feed_b4_b5_and_naive():
    now = datetime(2026, 12, 9, 7, 0, tzinfo=TZ_TW)
    existing = [
        {
            "title": "X",
            "url": "https://ex.com/x",
            "published_at": "2026-12-06T07:00:00+08:00",
            "score": 5,
        },
        {
            "title": "Y",
            "url": "https://ex.com/y",
            "published_at": "2026-12-06T06:59:59+08:00",
            "score": 9,
        },
        {
            "title": "舊A",
            "url": "https://ex.com/a",
            "published_at": "2026-12-09T05:00:00+08:00",
            "score": 6,
        },
    ]
    new = [
        {
            "title": "C",
            "url": "https://ex.com/c",
            "published_at": "2026-12-09T06:40:00+08:00",
            "score": 7,
        },
        {
            "title": "新A",
            "url": "https://ex.com/a?utm_source=z",
            "published_at": "2026-12-09T06:50:00+08:00",
            "score": 10,
        },
    ]
    merged = merge_feed(existing, new, now)
    assert [e["title"] for e in merged] == ["C", "舊A", "X"]

    # B5: 同 published_at 時 score 高的在前
    tie = merge_feed(
        [
            {
                "title": "低分",
                "url": "https://ex.com/low",
                "published_at": "2026-12-09T06:00:00+08:00",
                "score": 3,
            }
        ],
        [
            {
                "title": "高分",
                "url": "https://ex.com/high",
                "published_at": "2026-12-09T06:00:00+08:00",
                "score": 8,
            }
        ],
        now,
    )
    assert [e["title"] for e in tie] == ["高分", "低分"]

    with pytest.raises(ValueError, match="timezone"):
        merge_feed([], [], datetime(2026, 12, 9, 7, 0))


# --- C. cli/feed.py ---


def _write_initial_feed(path: Path) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at": "2026-12-09T06:30:00+08:00",
        "entries": [
            {
                "title": "A",
                "summary": "舊摘要",
                "url": "https://ex.com/a",
                "category": "產業",
                "score": 6,
                "source": "hn",
                "published_at": "2026-12-09T05:00:00+08:00",
                "keywords": [],
                "related": [],
            }
        ],
        "sources": {},
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path.read_bytes()


def test_update_feed_c1_c2_c3_c4_and_bad_json(tmp_path):
    now = datetime(2026, 12, 9, 7, 0, tzinfo=TZ_TW)
    item_a = Item(
        "hn",
        "https://www.ex.com/a?utm_medium=rss",
        "a",
        datetime(2026, 12, 9, 5, 0, tzinfo=TZ_TW),
    )
    item_c = Item(
        "hn",
        "https://ex.com/c",
        "c",
        datetime(2026, 12, 9, 6, 40, tzinfo=TZ_TW),
    )

    # C1
    p1 = tmp_path / "c1" / "feed.json"
    _write_initial_feed(p1)
    analyzer1 = StubAnalyzer()
    added = feed_cli.update_feed(now, [StubSource("hn", [item_a, item_c])], analyzer1, p1)
    assert added == 1
    assert analyzer1.calls == [[item_c]]
    data1 = json.loads(p1.read_text(encoding="utf-8"))
    assert data1["updated_at"] == "2026-12-09T07:00:00+08:00"
    assert [e["title"] for e in data1["entries"]] == ["中文：c", "A"]

    # C2
    p2 = tmp_path / "c2" / "feed.json"
    _write_initial_feed(p2)
    analyzer2 = StubAnalyzer()
    added2 = feed_cli.update_feed(now, [StubSource("hn", [item_a])], analyzer2, p2)
    assert added2 == 0
    assert analyzer2.calls == []
    data2 = json.loads(p2.read_text(encoding="utf-8"))
    assert data2["updated_at"] == "2026-12-09T07:00:00+08:00"

    # C3: summarizer fails -> bytes untouched
    p3 = tmp_path / "c3" / "feed.json"
    before_bytes = _write_initial_feed(p3)
    analyzer3 = StubAnalyzer(error=RuntimeError("quota exceeded"))
    with pytest.raises(RuntimeError, match="quota exceeded"):
        feed_cli.update_feed(now, [StubSource("hn", [item_a, item_c])], analyzer3, p3)
    assert p3.read_bytes() == before_bytes

    # C4: one broken source, other source still works
    p4 = tmp_path / "c4" / "feed.json"
    analyzer4 = StubAnalyzer()
    sources4 = [
        StubSource("壞來源", error=RuntimeError("timeout")),
        StubSource("好來源", [item_c]),
    ]
    added4 = feed_cli.update_feed(now, sources4, analyzer4, p4)
    assert added4 == 1
    data4 = json.loads(p4.read_text(encoding="utf-8"))
    assert isinstance(data4["sources"]["壞來源"]["error"], str)
    assert data4["sources"]["壞來源"]["count"] == 0
    assert data4["sources"]["好來源"] == {"count": 1, "error": None}

    # Invalid JSON -> ValueError, file untouched
    p_bad = tmp_path / "bad" / "feed.json"
    p_bad.parent.mkdir(parents=True, exist_ok=True)
    p_bad.write_bytes(b"{not-valid-json")
    with pytest.raises(ValueError):
        feed_cli.update_feed(now, [StubSource("hn", [item_c])], StubAnalyzer(), p_bad)
    assert p_bad.read_bytes() == b"{not-valid-json"


def test_feed_main_agy_failure_never_falls_back_to_fake(monkeypatch, tmp_path, capsys):
    feed_path = tmp_path / "feed" / "feed.json"
    before = _write_initial_feed(feed_path)
    recent_item = Item(
        "hn",
        "https://ex.com/brand-new",
        "Brand New",
        datetime.now(TZ_TW) - timedelta(minutes=10),
    )
    monkeypatch.setattr(
        feed_cli, "build_sources", lambda *args: [StubSource("hn", [recent_item])]
    )

    def fail_run(prompt: str) -> str:
        raise RuntimeError("agy down")

    monkeypatch.setattr(feed_cli, "AgySummarizer", lambda: AgySummarizer(run=fail_run))

    rc = feed_cli.main(["--path", str(feed_path), "--summarizer", "agy"])
    assert rc == 1
    assert feed_path.read_bytes() == before
    assert "agy down" in capsys.readouterr().out


def test_feed_main_fake_summarizer(monkeypatch, tmp_path):
    feed_path = tmp_path / "feed" / "feed.json"
    recent_item = Item(
        "hn",
        "https://ex.com/fake-ok",
        "Fake Headline",
        datetime.now(TZ_TW) - timedelta(minutes=10),
        engagement=5,
    )
    monkeypatch.setattr(
        feed_cli, "build_sources", lambda *args: [StubSource("hn", [recent_item])]
    )

    def forbidden():
        raise AssertionError("fake 模式不應建立 AgySummarizer")

    monkeypatch.setattr(feed_cli, "AgySummarizer", forbidden)
    rc = feed_cli.main(["--path", str(feed_path), "--summarizer", "fake"])
    assert rc == 0
    data = json.loads(feed_path.read_text(encoding="utf-8"))
    assert [e["title"] for e in data["entries"]] == ["Fake Headline"]


# --- D. cli/update.py ---


def test_run_update_d1_d2_d3_d4(tmp_path, capsys):
    # D1
    out1 = tmp_path / "d1"
    out1.mkdir()
    (out1 / "2026-12-08.json").write_text("{}", encoding="utf-8")
    (out1 / "notes.json").write_text("{}", encoding="utf-8")
    now = datetime(2026, 12, 9, 7, 30, tzinfo=TZ_TW)
    calls: list[tuple] = []
    rc1 = update_cli.run_update(
        now,
        out1,
        feed_fn=lambda t: calls.append(("feed", t)),
        digest_fn=lambda d: calls.append(("digest", d)),
        build_fn=lambda: calls.append(("build",)),
    )
    assert rc1 == 0
    assert calls == [("feed", now), ("digest", date(2026, 12, 9)), ("build",)]

    # D2
    out2 = tmp_path / "d2"
    out2.mkdir()
    (out2 / "2026-12-09.json").write_text(
        '{"date":"2026-12-09","entries":[]}', encoding="utf-8"
    )
    calls2: list[str] = []
    rc2 = update_cli.run_update(
        now,
        out2,
        feed_fn=lambda t: calls2.append("feed"),
        digest_fn=lambda d: calls2.append("digest"),
        build_fn=lambda: calls2.append("build"),
    )
    assert rc2 == 0
    assert calls2 == ["feed", "build"]

    # D3: feed_fn throws -> digest & build still run, returns 1
    calls3: list[str] = []

    def bad_feed(t):
        calls3.append("feed")
        raise RuntimeError("feed boom")

    rc3 = update_cli.run_update(
        now,
        out1,
        feed_fn=bad_feed,
        digest_fn=lambda d: calls3.append("digest"),
        build_fn=lambda: calls3.append("build"),
    )
    assert rc3 == 1
    assert calls3 == ["feed", "digest", "build"]
    assert "feed boom" in capsys.readouterr().out

    # D4: 06:30 -> no digest
    calls4: list[str] = []
    rc4 = update_cli.run_update(
        datetime(2026, 12, 9, 6, 30, tzinfo=TZ_TW),
        out1,
        feed_fn=lambda t: calls4.append("feed"),
        digest_fn=lambda d: calls4.append("digest"),
        build_fn=lambda: calls4.append("build"),
    )
    assert rc4 == 0
    assert calls4 == ["feed", "build"]

    # digest_fn fails -> build still runs, returns 1
    calls5: list[str] = []

    def bad_digest(d):
        calls5.append("digest")
        raise RuntimeError("digest boom")

    rc5 = update_cli.run_update(
        now,
        out1,
        feed_fn=lambda t: calls5.append("feed"),
        digest_fn=bad_digest,
        build_fn=lambda: calls5.append("build"),
    )
    assert rc5 == 1
    assert calls5 == ["feed", "digest", "build"]

    # naive now -> ValueError
    with pytest.raises(ValueError, match="timezone"):
        update_cli.run_update(
            datetime(2026, 12, 9, 7, 30),
            out1,
            feed_fn=lambda t: None,
            digest_fn=lambda d: None,
            build_fn=lambda: None,
        )


def test_update_main_wiring_and_nonzero_digest(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "output").mkdir()
    monkeypatch.setattr(update_cli, "build_sources", lambda *args: [StubSource("hn", [])])
    monkeypatch.setattr(update_cli, "AgySummarizer", lambda: StubAnalyzer())
    monkeypatch.setattr(update_cli, "daily_due", lambda now, existing: date(2026, 12, 9))

    digest_args = []
    build_calls = []

    def fake_digest_main(argv):
        digest_args.append(argv)
        return 1

    monkeypatch.setattr(update_cli.digest_cli, "main", fake_digest_main)
    monkeypatch.setattr(update_cli.site_build, "build_site", lambda: build_calls.append(True) or [])

    rc = update_cli.main([])
    assert rc == 1
    assert digest_args == [["--date", "2026-12-09"]]
    assert build_calls == [True]
    assert (tmp_path / "output" / "feed" / "feed.json").is_file()


# --- E. site_builder/build.py ---


def test_site_builder_feed_json_e1_e2(tmp_path):
    out_dir = tmp_path / "output"
    pub_dir = tmp_path / "public"
    (out_dir / "feed").mkdir(parents=True)

    daily_payload = {
        "date": "2026-12-09",
        "generated_at": "2026-12-09T07:00:00+08:00",
        "entries": [
            {
                "title": "日報標題",
                "summary": "日報摘要",
                "url": "https://ex.com/daily",
                "category": "產業",
                "score": 8,
                "source": "hn",
                "published_at": "2026-12-09T06:00:00+08:00",
                "keywords": ["AI"],
                "related": [],
            }
        ],
        "top_urls": ["https://ex.com/daily"],
        "keywords": ["AI"],
        "learn": None,
        "sources": {},
    }
    (out_dir / "2026-12-09.json").write_text(
        json.dumps(daily_payload, ensure_ascii=False), encoding="utf-8"
    )

    feed_payload = {
        "updated_at": "2026-12-09T07:30:00+08:00",
        "entries": [
            {
                "title": "快訊專屬標題",
                "summary": "快訊摘要",
                "url": "https://ex.com/feed-only",
                "category": "新模型",
                "score": 9,
                "source": "rss:openai",
                "published_at": "2026-12-09T07:10:00+08:00",
                "keywords": ["快訊"],
                "related": [],
            },
            {
                "title": "<script>x</script>",
                "summary": "安全測試",
                "url": "https://ex.com/xss",
                "category": "產業",
                "score": 5,
                "source": "hn",
                "published_at": "2026-12-09T07:05:00+08:00",
                "keywords": [],
                "related": [],
            },
        ],
        "sources": {"openai": {"count": 1, "error": None}},
    }
    (out_dir / "feed" / "feed.json").write_text(
        json.dumps(feed_payload, ensure_ascii=False), encoding="utf-8"
    )

    build_site(str(out_dir), str(pub_dir))

    feed_html = (pub_dir / "feed.html").read_text(encoding="utf-8")
    archive_html = (pub_dir / "archive.html").read_text(encoding="utf-8")
    daily_html = (pub_dir / "daily" / "2026-12-09.html").read_text(encoding="utf-8")

    # E1
    assert "快訊專屬標題" in feed_html
    assert "更新於 2026-12-09 07:30" in feed_html
    assert "日報標題" not in feed_html
    assert "快訊專屬標題" not in archive_html
    assert "快訊專屬標題" not in daily_html
    assert 'http-equiv="refresh"' not in feed_html

    # E2
    assert "&lt;script&gt;x&lt;/script&gt;" in feed_html
    assert "<script>x" not in feed_html


# --- F. cli/schedule_plist.py ---


def test_render_plist_and_cli(capsys):
    project_dir = Path("/tmp/demo-project")
    python_path = Path("/tmp/demo-project/.venv/bin/python")
    raw = schedule_plist_cli.render_plist(project_dir, python_path)
    parsed = plistlib.loads(raw)

    assert schedule_plist_cli.LABEL == "com.aidaily.update"
    assert parsed["Label"] == "com.aidaily.update"
    assert parsed["ProgramArguments"] == [str(python_path), "-m", "cli.update"]
    assert parsed["WorkingDirectory"] == str(project_dir)
    assert parsed["StartInterval"] == 1800
    assert parsed["RunAtLoad"] is True
    expected_log = str(project_dir / "logs" / "update.log")
    assert parsed["StandardOutPath"] == expected_log
    assert parsed["StandardErrorPath"] == expected_log
    path_env = parsed["EnvironmentVariables"]["PATH"]
    assert path_env.startswith("/opt/homebrew/bin:")
    assert "/usr/bin" in path_env.split(":")

    rc = schedule_plist_cli.main([])
    assert rc == 0
    out = capsys.readouterr().out
    loaded = plistlib.loads(out.encode("utf-8"))
    assert loaded["Label"] == "com.aidaily.update"

    proc = subprocess.run(
        [sys.executable, "-m", "cli.schedule_plist"],
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")
    loaded_cli = plistlib.loads(proc.stdout)
    assert loaded_cli["Label"] == "com.aidaily.update"
    assert loaded_cli["StartInterval"] == 1800
