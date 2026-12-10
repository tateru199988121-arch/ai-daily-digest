import json
import subprocess
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from core.models import Item
from llm.agy import AgySummarizer


@pytest.fixture
def items():
    return [Item("hn", f"https://example.com/{i}", f"English {i}",
                 datetime(2026, 12, 8, tzinfo=timezone.utc), text_excerpt="摘錄" * 200)
            for i in range(2)]


@pytest.mark.parametrize("prefix,suffix", [("", ""), ("```json\n", "\n```"),
                                            ("前面雜字\n```json\n", "\n```\n後面雜字")])
def test_agy_extracts_json_and_calls_injected_run_once(items, prefix, suffix):
    """全部兩則一次送出；圍欄或雜字仍解析，回覆最後交驗證器補齊漏掉的id1。"""
    calls = []
    response = {"items": [{"id": 0, "title_zh": "中文標題", "summary_zh": "中文摘要。重要原因。",
                            "category": "研究", "importance": 12, "keywords": ["AI", "agent"]}],
                "learn": {"id": 0, "how": "跑範例，約 10 分鐘"}}

    def run(prompt):
        calls.append(prompt)
        return prefix + json.dumps(response, ensure_ascii=False) + suffix

    analyses, learn = AgySummarizer(run=run).analyze(items)
    assert len(calls) == 1
    payload = json.loads(calls[0].split("輸入資料：\n", 1)[1])
    assert payload == [{"id": i, "source": "hn", "title": f"English {i}",
                        "excerpt": items[i].text_excerpt[:300]} for i in range(2)]
    for instruction in ("繁體中文", "不要使用任何工具", "JSON", "2～3", "1～10", "2～4", "多久"):
        assert instruction in calls[0]
    assert analyses[0].entry.title == "中文標題"
    assert analyses[0].entry.score == 10
    assert analyses[1].entry.title == "English 1"
    assert analyses[1].entry.score == 1
    assert learn.summary == "跑範例，約 10 分鐘"


@pytest.mark.parametrize("reply", ["", "沒有 JSON", "```json\n{broken}\n```", "{\"items\": []", None])
def test_agy_bad_json_raises_runtime_error(items, reply):
    with pytest.raises(RuntimeError, match="JSON"):
        AgySummarizer(run=lambda prompt: reply).analyze(items)


def test_empty_items_do_not_invoke_run():
    def run(prompt):
        raise AssertionError("空資料不需呼叫 LLM")

    assert AgySummarizer(run=run).analyze([]) == ([], None)


def test_default_runner_command_and_response(monkeypatch, items):
    """subprocess由假函式取代；驗證sandbox/model/json/15m參數與DEVNULL，不啟動agy。"""
    calls = []

    def run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout=json.dumps({"status": "SUCCESS", "response":
                               '{"items": [], "learn": null}'}), stderr="")

    monkeypatch.setattr("llm.agy.subprocess.run", run)
    analyses, learn = AgySummarizer(model="test-model").analyze(items)
    assert len(analyses) == 2
    assert learn is None
    assert len(calls) == 1
    command, kwargs = calls[0]
    assert command[:2] == ["agy", "-p"]
    assert "English 0" in command[2]
    assert command[3:] == ["--sandbox", "--model", "test-model", "--output-format", "json",
                            "--print-timeout", "15m"]
    assert kwargs == {"stdin": subprocess.DEVNULL, "capture_output": True,
                      "text": True, "timeout": 900}


@pytest.mark.parametrize("code,stdout,stderr,message", [
    (2, "", "sandbox denied", "sandbox denied"),
    (0, '{"status":"FAILED","response":"{}"}', "", "SUCCESS"),
    (0, "invalid outer json", "", "合法 JSON"),
    (0, '{"status":"SUCCESS","response":{}}', "", "response"),
    (0, "[]", "", "SUCCESS"),
])
def test_default_runner_rejects_invalid_envelope(monkeypatch, items, code, stdout, stderr, message):
    monkeypatch.setattr("llm.agy.subprocess.run", lambda *args, **kwargs:
                        SimpleNamespace(returncode=code, stdout=stdout, stderr=stderr))
    with pytest.raises(RuntimeError, match=message):
        AgySummarizer().analyze(items)


@pytest.mark.parametrize("error", [FileNotFoundError("missing agy"),
                                  subprocess.TimeoutExpired("agy", 900)])
def test_default_runner_wraps_launch_and_timeout_errors(monkeypatch, items, error):
    def run(*args, **kwargs):
        raise error

    monkeypatch.setattr("llm.agy.subprocess.run", run)
    with pytest.raises(RuntimeError, match="agy 執行失敗"):
        AgySummarizer().analyze(items)
