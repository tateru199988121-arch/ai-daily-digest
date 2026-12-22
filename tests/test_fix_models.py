"""驗證 Gemini 備援模型清單、重試退避、罐頭稿不上架、日報防呆與自動重做。"""

from __future__ import annotations

from datetime import date, datetime, timezone
import json
from pathlib import Path

import httpx
import pytest

import cli.digest as digest_cli
import cli.podcast as podcast_cli
import cli.update as update_cli
from core.models import Item
from llm.gemini import FALLBACK_GEMINI_MODELS


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("離線測試不准連網")

    monkeypatch.setattr("socket.socket.connect", blocked)
    monkeypatch.setattr("socket.socket.connect_ex", blocked)


class _FakeResp:
    def __init__(self, status_code: int, payload: dict | None = None, text: str = ""):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = text or json.dumps(self._payload)

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            req = httpx.Request("POST", "https://example.invalid")
            resp = httpx.Response(self.status_code, request=req)
            raise httpx.HTTPStatusError(f"HTTP {self.status_code}", request=req, response=resp)


def _valid_script_payload(tag: str = "ok") -> dict:
    body = "\n".join(
        [
            f"Maya：大家好，歡迎收聽今天的科技新聞播報，我是 Maya，本節目由 AI 語音為您播報，測試標記 {tag}。",
            "Liam：大家好我是 Liam，今天我們來聊聊最新發佈的開源大型語言模型與推論加速技術，這些更新對開發者和企業影響非常深遠。",
            "Maya：沒錯，尤其是邊緣裝置與本地部署的成本大幅下降，讓更多台灣與全球的團隊都能輕鬆打造自己的 AI 代理人與自動化工作流。",
            "Liam：對，而且生態系工具也越來越成熟，從語音合成到長文本處理都有顯著進步，我們等一下會逐一拆解背後的技術細節與產業影響。",
        ]
    )
    assert len(body) >= 200
    return {"candidates": [{"content": {"parts": [{"text": body}]}}]}


def test_fallback_models_constant_and_no_old_model_in_code():
    assert FALLBACK_GEMINI_MODELS == (
        "gemini-3.1-flash-lite",
        "gemini-3.5-flash",
        "gemini-3.6-flash",
    )
    assert podcast_cli.FALLBACK_GEMINI_MODELS is FALLBACK_GEMINI_MODELS

    repo_root = Path(__file__).resolve().parent.parent
    offenders: list[str] = []
    for py_file in sorted(repo_root.rglob("*.py")):
        rel = py_file.relative_to(repo_root)
        if rel.parts[0] in {"tests", ".venv", "venv", "output"}:
            continue
        if "gemini-2.5-flash" in py_file.read_text(encoding="utf-8"):
            offenders.append(str(rel))
    assert offenders == []


def test_script_via_gemini_primary_503_four_times_then_first_fallback_200(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-key-xyz")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    called_urls: list[str] = []
    sleeps: list[float] = []

    def fake_post(url, headers, json, timeout):
        called_urls.append(url)
        if "gemini-3.5-flash-lite" in url:
            return _FakeResp(503, {"error": "unavailable"})
        return _FakeResp(200, _valid_script_payload("fb1"))

    monkeypatch.setattr(podcast_cli.httpx, "post", fake_post)

    script = podcast_cli._script_via_gemini("prompt", "zh-TW", sleep_fn=sleeps.append)
    assert "測試標記 fb1" in script
    assert len(called_urls) == 5
    assert all("gemini-3.5-flash-lite" in u for u in called_urls[:4])
    assert "gemini-3.1-flash-lite" in called_urls[4]
    assert sleeps == [5, 20, 60]


def test_script_via_gemini_primary_429_once_then_200(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-key-xyz")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    called_urls: list[str] = []
    sleeps: list[float] = []

    def fake_post(url, headers, json, timeout):
        called_urls.append(url)
        if len(called_urls) == 1:
            return _FakeResp(429, {"error": "rate limited"})
        return _FakeResp(200, _valid_script_payload("retry-ok"))

    monkeypatch.setattr(podcast_cli.httpx, "post", fake_post)

    script = podcast_cli._script_via_gemini("prompt", "zh-TW", sleep_fn=sleeps.append)
    assert "測試標記 retry-ok" in script
    assert len(called_urls) == 2
    assert all("gemini-3.5-flash-lite" in u for u in called_urls)
    assert sleeps == [5]


def test_script_via_gemini_all_404_lists_all_four_models_and_no_sleep_or_key(monkeypatch):
    api_key = "AIzaSySecretKey1234567890"
    monkeypatch.setenv("GEMINI_API_KEY", api_key)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    sleeps: list[float] = []

    def fake_post(url, headers, json, timeout):
        return _FakeResp(404, {"error": f"not found with key {api_key}"})

    monkeypatch.setattr(podcast_cli.httpx, "post", fake_post)

    with pytest.raises(RuntimeError) as exc_info:
        podcast_cli._script_via_gemini("prompt", "zh-TW", sleep_fn=sleeps.append)

    msg = str(exc_info.value)
    for model_name in (
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3.5-flash",
        "gemini-3.6-flash",
    ):
        assert model_name in msg
    assert api_key not in msg
    assert sleeps == []


def test_script_via_gemini_timeout_retries_and_fallback_retries_with_5s(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-key-xyz")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    called_urls: list[str] = []
    sleeps: list[float] = []

    def fake_post(url, headers, json, timeout):
        called_urls.append(url)
        if "gemini-3.5-flash-lite" in url:
            raise httpx.ReadTimeout("timed out")
        if "gemini-3.1-flash-lite" in url:
            return _FakeResp(503, {"error": "busy"})
        return _FakeResp(200, _valid_script_payload("fb2"))

    monkeypatch.setattr(podcast_cli.httpx, "post", fake_post)

    script = podcast_cli._script_via_gemini("prompt", "zh-TW", sleep_fn=sleeps.append)
    assert "測試標記 fb2" in script
    # primary: 4 calls (sleeps 5, 20, 60), fb1: 2 calls (sleep 5), fb2: 1 call
    assert sleeps == [5, 20, 60, 5]
    assert "gemini-3.5-flash" in called_urls[-1]


def _write_sample_issue(out_dir: Path, issue_date: str = "2026-12-17") -> Path:
    issue = {
        "date": issue_date,
        "generated_at": f"{issue_date}T07:00:00+08:00",
        "entries": [
            {
                "title": "重大 AI 突破",
                "summary": "中文摘要內容",
                "url": "https://example.com/news-1",
                "category": "新模型",
                "score": 9,
                "source": "rss:openai",
                "published_at": f"{issue_date}T01:00:00+00:00",
                "keywords": ["AI"],
                "related": [],
            }
        ],
        "top_urls": ["https://example.com/news-1"],
        "keywords": ["AI"],
        "learn": None,
        "sources": {"openai": {"count": 1, "error": None}},
    }
    issue_path = out_dir / f"{issue_date}.json"
    issue_path.write_text(json.dumps(issue, ensure_ascii=False), encoding="utf-8")
    return issue_path


def test_podcast_refuses_template_fallback_when_non_template_requested(tmp_path):
    out_dir = tmp_path / "output"
    out_dir.mkdir()
    podcast_dir = out_dir / "podcast"
    issue_path = _write_sample_issue(out_dir)

    tts_calls = []

    def fake_tts(script, out_mp3, tts_engine, lang):
        tts_calls.append(out_mp3)
        out_mp3.write_bytes(b"SHOULD_NOT_WRITE")
        return "fake-tts", 300.0

    # 無舊檔時：丟例外、TTS 0 次、無新檔
    with pytest.raises(RuntimeError):
        podcast_cli.generate_podcast_for_issue(
            issue_path,
            podcast_dir,
            lang="zh-TW",
            backend="gemini",
            script_fn=lambda issue, backend, lang: ("Maya：罐頭稿", "template"),
            tts_fn=fake_tts,
        )
    assert tts_calls == []
    assert not (podcast_dir / "2026-12-17.mp3").exists()
    assert not (podcast_dir / "2026-12-17.json").exists()

    # 已有舊 mp3 與 template json 時：重做仍拿到 template → 丟例外、TTS 0 次、舊檔位元組不變
    podcast_dir.mkdir(parents=True, exist_ok=True)
    old_mp3_bytes = b"OLD_MP3_BYTES_12345"
    old_json_bytes = json.dumps({"backend": "template", "title": "old"}).encode("utf-8")
    mp3_path = podcast_dir / "2026-12-17.mp3"
    meta_path = podcast_dir / "2026-12-17.json"
    mp3_path.write_bytes(old_mp3_bytes)
    meta_path.write_bytes(old_json_bytes)

    with pytest.raises(RuntimeError):
        podcast_cli.generate_podcast_for_issue(
            issue_path,
            podcast_dir,
            lang="zh-TW",
            backend="gemini",
            script_fn=lambda issue, backend, lang: ("Maya：罐頭稿", "template"),
            tts_fn=fake_tts,
        )
    assert tts_calls == []
    assert mp3_path.read_bytes() == old_mp3_bytes
    assert meta_path.read_bytes() == old_json_bytes


def test_podcast_auto_redoes_template_metadata_and_skips_gemini_metadata(tmp_path):
    out_dir = tmp_path / "output"
    out_dir.mkdir()
    podcast_dir = out_dir / "podcast"
    podcast_dir.mkdir()
    issue_path = _write_sample_issue(out_dir)

    mp3_path = podcast_dir / "2026-12-17.mp3"
    meta_path = podcast_dir / "2026-12-17.json"
    mp3_path.write_bytes(b"OLD_TEMPLATE_MP3")
    meta_path.write_text(json.dumps({"backend": "template"}), encoding="utf-8")

    script_calls = []
    tts_calls = []

    def ok_script(issue, backend, lang):
        script_calls.append((backend, lang))
        return "Maya：正式稿開場。\nLiam：正式稿回應。", "gemini"

    def ok_tts(script, out_mp3, tts_engine, lang):
        tts_calls.append(lang)
        out_mp3.write_bytes(b"NEW_GEMINI_MP3")
        return "gemini-tts (test)", 400.0

    # 舊 metadata backend=template → 重做一次且覆蓋
    podcast_cli.generate_podcast_for_issue(
        issue_path,
        podcast_dir,
        lang="zh-TW",
        backend="gemini",
        script_fn=ok_script,
        tts_fn=ok_tts,
    )
    assert len(script_calls) == 1
    assert len(tts_calls) == 1
    assert mp3_path.read_bytes() == b"NEW_GEMINI_MP3"
    assert json.loads(meta_path.read_text(encoding="utf-8"))["backend"] == "gemini"

    # 舊 metadata backend=gemini → 0 次
    podcast_cli.generate_podcast_for_issue(
        issue_path,
        podcast_dir,
        lang="zh-TW",
        backend="gemini",
        script_fn=ok_script,
        tts_fn=ok_tts,
    )
    assert len(script_calls) == 1
    assert len(tts_calls) == 1


def test_podcast_cli_explicit_backend_template_still_outputs(tmp_path, monkeypatch):
    out_dir = tmp_path / "output"
    out_dir.mkdir()
    _write_sample_issue(out_dir)

    def fake_tts(script, out_mp3, tts_engine, lang):
        out_mp3.parent.mkdir(parents=True, exist_ok=True)
        out_mp3.write_bytes(b"TEMPLATE_MP3")
        return "fake-tts", 180.0

    real_gen = podcast_cli.generate_podcast_for_issue

    def wrapped_gen(*args, **kwargs):
        kwargs["tts_fn"] = fake_tts
        return real_gen(*args, **kwargs)

    monkeypatch.setattr(podcast_cli, "generate_podcast_for_issue", wrapped_gen)

    rc = podcast_cli.main(
        [
            "--date",
            "2026-12-17",
            "--output-dir",
            str(out_dir),
            "--langs",
            "zh-TW",
            "--backend",
            "template",
        ]
    )
    assert rc == 0
    meta = json.loads((out_dir / "podcast" / "2026-12-17.json").read_text(encoding="utf-8"))
    assert meta["backend"] == "template"
    assert (out_dir / "podcast" / "2026-12-17.mp3").read_bytes() == b"TEMPLATE_MP3"


class _FakeSource:
    def __init__(self, name: str, items: list[Item]):
        self.name = name
        self.items = items

    def fetch(self, since):
        return self.items


def test_digest_failure_before_noon_writes_nothing_and_returns_1(monkeypatch, tmp_path, capsys):
    item = Item(
        "hn",
        "https://example.com/1",
        "Breaking AI",
        datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc),
        engagement=8,
    )
    monkeypatch.setattr(digest_cli, "build_sources", lambda *a: [_FakeSource("hn", [item])])

    class FailingGemini:
        def analyze(self, items):
            raise RuntimeError("503 unavailable")

    monkeypatch.setattr(digest_cli, "GeminiSummarizer", FailingGemini)

    now_0700 = datetime.fromisoformat("2026-12-17T07:00:00+08:00")
    rc = digest_cli.main(
        ["--date", "2026-12-17", "--out", str(tmp_path), "--summarizer", "gemini"],
        now_fn=lambda: now_0700,
    )
    assert rc == 1
    assert not (tmp_path / "2026-12-17.md").exists()
    assert not (tmp_path / "2026-12-17.json").exists()
    assert "警告" in capsys.readouterr().out


def test_digest_failure_after_noon_falls_back_to_fake_and_sets_summarizer(monkeypatch, tmp_path):
    item = Item(
        "hn",
        "https://example.com/1",
        "Breaking AI",
        datetime(2026, 12, 16, 10, 0, tzinfo=timezone.utc),
        engagement=8,
    )
    monkeypatch.setattr(digest_cli, "build_sources", lambda *a: [_FakeSource("hn", [item])])

    class FailingGemini:
        def analyze(self, items):
            raise RuntimeError("503 unavailable")

    monkeypatch.setattr(digest_cli, "GeminiSummarizer", FailingGemini)

    now_1230 = datetime.fromisoformat("2026-12-17T12:30:00+08:00")
    rc = digest_cli.main(
        ["--date", "2026-12-17", "--out", str(tmp_path), "--summarizer", "gemini"],
        now_fn=lambda: now_1230,
    )
    assert rc == 0
    assert (tmp_path / "2026-12-17.md").is_file()
    data = json.loads((tmp_path / "2026-12-17.json").read_text(encoding="utf-8"))
    assert data["summarizer"] == "fake"


def test_update_redoes_today_fake_digest_and_skips_gemini_or_legacy(tmp_path):
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    now = datetime.fromisoformat("2026-12-17T08:00:00+08:00")
    today_json = output_dir / "2026-12-17.json"

    # summarizer: fake → digest 呼叫 1 次
    today_json.write_text(json.dumps({"date": "2026-12-17", "entries": [], "summarizer": "fake"}), encoding="utf-8")
    calls: list[tuple] = []
    rc = update_cli.run_update(
        now,
        output_dir,
        feed_fn=lambda t: calls.append(("feed", t)),
        digest_fn=lambda d: calls.append(("digest", d)),
        build_fn=lambda: calls.append(("build",)),
        summarizer="gemini",
    )
    assert rc == 0
    assert calls == [("feed", now), ("digest", date(2026, 12, 17)), ("build",)]

    # summarizer: gemini → digest 呼叫 0 次
    today_json.write_text(json.dumps({"date": "2026-12-17", "entries": [], "summarizer": "gemini"}), encoding="utf-8")
    calls.clear()
    rc = update_cli.run_update(
        now,
        output_dir,
        feed_fn=lambda t: calls.append(("feed", t)),
        digest_fn=lambda d: calls.append(("digest", d)),
        build_fn=lambda: calls.append(("build",)),
        summarizer="gemini",
    )
    assert rc == 0
    assert calls == [("feed", now), ("build",)]

    # 沒有 summarizer 欄位的舊檔 → digest 呼叫 0 次
    today_json.write_text(json.dumps({"date": "2026-12-17", "entries": []}), encoding="utf-8")
    calls.clear()
    rc = update_cli.run_update(
        now,
        output_dir,
        feed_fn=lambda t: calls.append(("feed", t)),
        digest_fn=lambda d: calls.append(("digest", d)),
        build_fn=lambda: calls.append(("build",)),
        summarizer="gemini",
    )
    assert rc == 0
    assert calls == [("feed", now), ("build",)]


def test_update_digest_failure_does_not_block_build(tmp_path):
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    now = datetime.fromisoformat("2026-12-17T08:00:00+08:00")
    calls: list[tuple] = []

    def failing_digest(d):
        calls.append(("digest", d))
        raise RuntimeError("digest failed")

    rc = update_cli.run_update(
        now,
        output_dir,
        feed_fn=lambda t: calls.append(("feed", t)),
        digest_fn=failing_digest,
        build_fn=lambda: calls.append(("build",)),
        summarizer="gemini",
    )
    assert rc == 1
    assert calls == [("feed", now), ("digest", date(2026, 12, 17)), ("build",)]


def test_workflow_checks_out_latest_main():
    """依據：2026-12-11 與 12-17 兩次執行排隊時，後一次用觸發當下的舊 commit，重做節目且推送被拒。"""
    root = Path(__file__).resolve().parent.parent
    for name in (".github/workflows/auto-update.yml", "docs/auto-update.workflow.yml"):
        text = (root / name).read_text(encoding="utf-8")
        checkout = text.split("uses: actions/checkout@v4", 1)[1].split("- name:", 1)[0]
        assert "ref: main" in checkout, name
