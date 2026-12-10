import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from core.analysis import CATEGORIES, apply_llm_result
from core.models import DigestEntry, Item


@pytest.fixture
def items():
    return [Item("hn", f"https://example.com/{i}", f"Original {i}",
                 datetime(2026, 12, 8, tzinfo=timezone.utc)) for i in range(3)]


def test_analysis_spec_example(items):
    """C：id0 的15夾為10；漏id1→原文/產業/1；id2八卦與「高」→產業/5。
    id7越界、第二個id0忽略；learn2沿用工具教學的標題、分類、分數及原網址，摘要用how。
    """
    raw = json.loads((Path(__file__).parent / "fixtures" / "analysis_round3.json").read_text())
    analyses, learn = apply_llm_result(items, raw)
    assert len(analyses) == 3
    assert analyses[0].entry == DigestEntry(
        "新模型上市", "模型提供新能力。開發者可試用。", items[0].url, "新模型", 10
    )
    assert analyses[0].keywords == ["Gemini", "agent"]
    assert analyses[1].entry == DigestEntry("Original 1", "Original 1", items[1].url, "產業", 1)
    assert analyses[1].keywords == []
    assert analyses[2].entry == DigestEntry("工具教學", "可用工具建立流程。", items[2].url, "產業", 5)
    assert learn == DigestEntry("工具教學", "先安裝工具，再試一次範例，大約 15 分鐘。",
                                items[2].url, "產業", 5)
    assert CATEGORIES == ("新模型", "開發工具", "研究", "產業", "應用")


@pytest.mark.parametrize("importance, score", [(-8, 1), (0, 1), (7, 7), (11, 10),
                                                        (3.5, 5), (True, 5), (None, 5)])
def test_fields_are_validated_and_learning_falls_back(items, importance, score):
    """空標題摘要回原文，非整數分數為5；關鍵字只取前四個非空字串，學習空how回摘要。"""
    raw = {"items": [{"id": 0, "title_zh": " ", "summary_zh": None,
                      "category": [], "importance": importance,
                      "keywords": ["", None, " AI ", 5, "agent", " ", "工具", "模型", "第五個"]}],
           "learn": {"id": 0, "how": " "}}
    analyses, learn = apply_llm_result(items, raw)
    assert analyses[0].entry == DigestEntry("Original 0", "Original 0", items[0].url, "產業", score)
    assert analyses[0].keywords == ["AI", "agent", "工具", "模型"]
    assert learn == analyses[0].entry


@pytest.mark.parametrize("index", [-1, 3, True, 1.0, "1", None, [], {}])
def test_invalid_ids_are_ignored(items, index):
    """id須是真正整數且在[0,3)，布林、浮點、字串與容器都不能索引或覆寫。"""
    analyses, learn = apply_llm_result(items, {"items": [{"id": index}], "learn": {"id": index}})
    assert [row.entry.title for row in analyses] == [item.title for item in items]
    assert [row.entry.score for row in analyses] == [1, 1, 1]
    assert learn is None


@pytest.mark.parametrize("raw", [{}, {"items": None}, {"items": [None, 3, "bad"]},
                                      {"items": {}, "learn": []}])
def test_malformed_rows_use_missing_fallback(items, raw):
    analyses, learn = apply_llm_result(items, raw)
    assert len(analyses) == 3
    assert all(row.entry.score == 1 and row.keywords == [] for row in analyses)
    assert learn is None
    assert apply_llm_result([], raw) == ([], None)


def test_first_duplicate_wins_and_nonlist_keywords_are_discarded(items):
    analyses, learn = apply_llm_result(items, {
        "items": [{"id": 0, "title_zh": "第一個", "summary_zh": "摘要", "keywords": "AI"},
                  {"id": 0, "title_zh": "第二個"}],
        "learn": {"id": 1, "how": "動手做"},
    })
    assert analyses[0].entry.title == "第一個"
    assert analyses[0].entry.summary == "摘要"
    assert analyses[0].keywords == []
    assert learn == DigestEntry("Original 1", "動手做", items[1].url, "產業", 1)
