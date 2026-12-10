"""core/trending.py 的規格測試。"""


def test_count_keywords_deduplicates_within_same_item():
    """對應需求：「前面先做把資料整理出來 抓到最近關鍵字的東西」。
    期望值：同一則裡重複出現的 "GPT-6" 只算 1 次；三則合計 GPT-6=2、OpenAI=1、Claude=1。
    """
    from core.trending import count_keywords

    per_item = [["GPT-6", "OpenAI"], ["GPT-6", "GPT-6"], ["Claude"]]
    assert count_keywords(per_item) == {"GPT-6": 2, "OpenAI": 1, "Claude": 1}


def test_count_keywords_empty_inputs():
    """對應需求：「抓到最近關鍵字的東西」（空輸入邊界）。
    期望值：空列表或全空子列表皆回傳 {}。
    """
    from core.trending import count_keywords

    assert count_keywords([]) == {}
    assert count_keywords([[], []]) == {}


def test_rising_keywords_spec_example():
    """對應需求：「前面先做把資料整理出來 抓到最近關鍵字的東西」。
    期望值：baseline 為 GPT-6=0、Claude=35/7=5、Gemini=7/7=1、agent=14/7=2；
    Claude 6 < 2*5=10 落選；RAG 2 < min_count=3 落選；
    入選者依 today - baseline 排序：GPT-6 (10-0=10) > agent (7-2=5) > Gemini (3-1=2)。
    """
    from core.trending import rising_keywords

    today = {"GPT-6": 10, "Claude": 6, "Gemini": 3, "RAG": 2, "agent": 7}
    prev7 = {"GPT-6": 0, "Claude": 35, "Gemini": 7, "agent": 14}
    assert rising_keywords(today, prev7) == ["GPT-6", "agent", "Gemini"]


def test_rising_keywords_tie_breaks_alphabetically():
    """對應需求：「抓到最近關鍵字的東西」（差值相同時依字母序）。
    期望值："b" 與 "a" 皆為 today=4、baseline=0、差值=4，依字母序輸出 ["a", "b"]。
    """
    from core.trending import rising_keywords

    assert rising_keywords({"b": 4, "a": 4}, {}) == ["a", "b"]


def test_rising_keywords_exact_ratio_boundary_without_float_error():
    """對應需求：「抓到最近關鍵字的東西」（門檻精確分數比較邊界）。
    期望值：prev7=11 時 baseline=11/7，2*baseline=22/7 > 3，today=3 落選；
    prev7=10 時 baseline=10/7，2*baseline=20/7 <= 3，today=3 入選；
    today 為空時回傳 []。
    """
    from core.trending import rising_keywords

    assert rising_keywords({"K_drop": 3, "K_pass": 3}, {"K_drop": 11, "K_pass": 10}) == ["K_pass"]
    assert rising_keywords({}, {"GPT-6": 7}) == []
