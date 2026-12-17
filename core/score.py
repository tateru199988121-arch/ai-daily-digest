"""重要度分數正規化：全專案唯一判斷新聞重要度（1–10 分）的入口。"""

from __future__ import annotations

import math
from typing import Any


def importance(value: Any) -> int:
    """回傳合法的 1–10 整數重要度；其餘（含 <=0、>10、bool、None、非數字、nan/inf）一律回 0 表示沒有評分。"""
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, int):
        return value if 1 <= value <= 10 else 0
    if isinstance(value, float):
        if not math.isfinite(value) or value < 1 or value > 10:
            return 0
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return 0
        try:
            num = float(text)
        except ValueError:
            return 0
        if not math.isfinite(num) or num < 1 or num > 10:
            return 0
        return int(num)
    return 0
