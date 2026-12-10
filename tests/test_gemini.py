"""GeminiSummarizer 離線單元測試（單批、分批索引平移、429 重試、缺金鑰與錯誤處理）。"""

from datetime import datetime, timezone
import json

import pytest

from core.models import Item
from llm.gemini import GeminiSummarizer


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("離線測試不准連網")

    monkeypatch.setattr("socket.socket.connect", blocked)
    monkeypatch.setattr("socket.socket.connect_ex", blocked)


def _sample_items(count: int) -> list[Item]:
    now = datetime(2026, 12, 10, 6, 0, tzinfo=timezone.utc)
    return [
        Item(
            source="rss:openai",
            url=f"https://example.com/item-{i}",
            title=f"AI News {i}",
            published_at=now,
            text_excerpt=f"Excerpt {i}",
        )
        for i in range(count)
    ]


def test_gemini_summarizer_parses_response_and_retries_429():
    calls = []
    sleeps = []

    def fake_post(url, headers, body):
        calls.append((url, headers))
        if len(calls) == 1:
            return 429, {"error": "rate limited"}
        reply_obj = {
            "items": [
                {
                    "id": 0,
                    "title_zh": "中文標題 0",
                    "summary_zh": "中文摘要 0",
                    "category": "新模型",
                    "importance": 9,
                    "keywords": ["Gemini"],
                    "same_event_as": None,
                }
            ],
            "learn": {"id": 0, "how": "下載範例並實際執行"},
        }
        return 200, {
            "candidates": [
                {"content": {"parts": [{"text": json.dumps(reply_obj, ensure_ascii=False)}]}}
            ]
        }

    summarizer = GeminiSummarizer(
        api_key="test-key",
        model="gemini-2.5-flash",
        http_post=fake_post,
        sleep_fn=sleeps.append,
    )
    analyses, learn = summarizer.analyze(_sample_items(1))
    assert len(calls) == 2
    assert sleeps == [5.0]
    assert calls[0][1]["x-goog-api-key"] == "test-key"
    assert analyses[0].entry.title == "中文標題 0"
    assert analyses[0].entry.score == 9
    assert learn is not None and learn.url == "https://example.com/item-0"


def test_gemini_summarizer_batches_and_shifts_same_event_index():
    batch_calls = 0

    def fake_post(url, headers, body):
        nonlocal batch_calls
        batch_calls += 1
        if batch_calls == 1:
            reply = {
                "items": [
                    {"id": 0, "title_zh": "A", "summary_zh": "S0", "category": "研究", "importance": 7, "keywords": ["AI"], "same_event_as": None},
                    {"id": 1, "title_zh": "B", "summary_zh": "S1", "category": "研究", "importance": 6, "keywords": ["AI"], "same_event_as": 0},
                ],
                "learn": {"id": 0, "how": "閱讀論文並重現實驗"},
            }
        else:
            reply = {
                "items": [
                    {"id": 0, "title_zh": "C", "summary_zh": "S2", "category": "產業", "importance": 8, "keywords": ["GPU"], "same_event_as": None},
                    {"id": 1, "title_zh": "D", "summary_zh": "S3", "category": "產業", "importance": 5, "keywords": ["GPU"], "same_event_as": 0},
                ],
                "learn": None,
            }
        return 200, {"candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]}

    summarizer = GeminiSummarizer(api_key="k", batch_size=2, http_post=fake_post)
    analyses, learn = summarizer.analyze(_sample_items(4))
    assert batch_calls == 2
    assert [a.entry.title for a in analyses] == ["A", "B", "C", "D"]
    assert [a.same_event_as for a in analyses] == [None, 0, None, 2]
    assert learn is not None and learn.title == "A"


def test_gemini_summarizer_missing_api_key_raises(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    summarizer = GeminiSummarizer(http_post=lambda *a: (200, {}))
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        summarizer.analyze(_sample_items(1))


def test_gemini_summarizer_empty_items_skips_http():
    called = []
    summarizer = GeminiSummarizer(api_key="", http_post=lambda *a: called.append(a))
    assert summarizer.analyze([]) == ([], None)
    assert called == []


def test_gemini_summarizer_falls_back_to_backup_model_on_503():
    urls_called = []

    def fake_post(url, headers, body):
        urls_called.append(url)
        if "gemini-3.5-flash-lite" in url:
            return 503, {"error": {"code": 503, "status": "UNAVAILABLE"}}
        reply = {
            "items": [
                {
                    "id": 0,
                    "title_zh": "備援成功標題",
                    "summary_zh": "備援摘要",
                    "category": "產業",
                    "importance": 8,
                    "keywords": ["AI"],
                    "same_event_as": None,
                }
            ],
            "learn": None,
        }
        return 200, {"candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]}

    summarizer = GeminiSummarizer(
        api_key="test-key",
        model="gemini-3.5-flash-lite",
        http_post=fake_post,
        sleep_fn=lambda _: None,
    )
    analyses, _ = summarizer.analyze(_sample_items(1))
    assert len(urls_called) == 4
    assert "gemini-2.5-flash-lite" in urls_called[-1]
    assert analyses[0].entry.title == "備援成功標題"
