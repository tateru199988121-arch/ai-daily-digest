"""core/analysis.py 處理 same_event_as 的規格測試（對應 task-08-fix）。"""

from datetime import datetime, timezone

from core.analysis import Analysis, apply_llm_result
from core.models import DigestEntry, Item


def _make_items(n: int) -> list[Item]:
    return [
        Item(
            "hn",
            f"https://example.com/{i}",
            f"Title {i}",
            datetime(2026, 12, 8, 10 + i, 0, tzinfo=timezone.utc),
        )
        for i in range(n)
    ]


def test_apply_llm_result_same_event_as_spec_cases():
    """推導（對應第 4 輪規格範例 1 與 task-08-fix）：
    n=5 時：
    - id=0 漏回 → fallback Analysis 的 same_event_as 為 None。
    - id=1, same_event_as=0 → 合法整數且在 [0, 5) 並不等於 1 → 0。
    - id=2, same_event_as=2 → 指向自己 → None。
    - id=3, same_event_as=9 → 超出範圍 (>= 5) → None。
    - id=4, same_event_as="0" → 字串非整數 → None。
    """
    items = _make_items(5)
    raw = {
        "items": [
            {"id": 1, "title_zh": "一", "summary_zh": "摘要一", "same_event_as": 0},
            {"id": 2, "title_zh": "二", "summary_zh": "摘要二", "same_event_as": 2},
            {"id": 3, "title_zh": "三", "summary_zh": "摘要三", "same_event_as": 9},
            {"id": 4, "title_zh": "四", "summary_zh": "摘要四", "same_event_as": "0"},
        ]
    }
    analyses, _ = apply_llm_result(items, raw)
    assert [a.same_event_as for a in analyses] == [None, 0, None, None, None]


def test_apply_llm_result_rejects_bool_negative_and_float_same_event_as():
    """推導：bool（True/False）、負數（-1）、浮點（0.0）皆不是合法索引整數，一律為 None。"""
    items = _make_items(4)
    raw = {
        "items": [
            {"id": 0, "same_event_as": True},
            {"id": 1, "same_event_as": False},
            {"id": 2, "same_event_as": -1},
            {"id": 3, "same_event_as": 0.0},
        ]
    }
    analyses, _ = apply_llm_result(items, raw)
    assert [a.same_event_as for a in analyses] == [None, None, None, None]


def test_analysis_default_same_event_as_is_none():
    """推導：Analysis 省略 same_event_as 時預設為 None，維持既有建構相容。"""
    entry = DigestEntry("標題", "摘要", "https://example.com/0", "研究", 5)
    analysis = Analysis(entry, ["AI"])
    assert analysis.same_event_as is None
