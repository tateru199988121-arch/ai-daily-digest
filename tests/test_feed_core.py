"""第 5 輪 B：快訊選取、保留期限及 entry 序列化。"""

from datetime import datetime

import pytest

from core.models import DigestEntry, Item


NOW = datetime.fromisoformat("2026-12-09T07:00:00+08:00")


def make_item(name, published_at, *, url=None, source="hn", engagement=0):
    return Item(
        source=source,
        url=url if url is not None else f"https://ex.com/{name}",
        title=name,
        published_at=datetime.fromisoformat(published_at),
        engagement=engagement,
    )


def make_entry(title, published_at, *, url=None, score=5):
    return {
        "title": title,
        "summary": "快訊摘要",
        "url": url if url is not None else f"https://ex.com/{title}",
        "category": "研究",
        "score": score,
        "source": "hn",
        "published_at": published_at,
        "keywords": [],
        "related": [],
    }


def test_b1_feed_window_is_previous_24_hours():
    """依據：規格第 5 輪 B1；手算：12/9 07:00 減 24 小時為 12/8 07:00，終點仍為 now。"""
    from core.feed import feed_window

    assert feed_window(NOW) == (
        datetime.fromisoformat("2026-12-08T07:00:00+08:00"),
        datetime.fromisoformat("2026-12-09T07:00:00+08:00"),
    )


def test_b2_select_new_uses_canonical_urls_and_half_open_window():
    """依據：規格第 5 輪 B2；手算：a 已有、d 早 1 秒、f 等於終點皆剔除；起點 e 與 c 由舊到新。"""
    from core.feed import select_new

    a = make_item("a", "2026-12-09T05:00:00+08:00", url="https://www.ex.com/a?utm_source=x")
    c = make_item("c", "2026-12-09T06:40:00+08:00")
    d = make_item("d", "2026-12-08T06:59:59+08:00")
    e = make_item("e", "2026-12-08T07:00:00+08:00")
    f = make_item("f", "2026-12-09T07:00:00+08:00")

    assert select_new([a, c, d, e, f], {"https://ex.com/a"}, NOW) == [e, c]


def test_b3_hf_papers_cap_keeps_highest_ten_engagements():
    """依據：規格第 5 輪 B3；手算：窗內 12 則 HF 取最高 10 則，去掉 engagement 1、2，留下 3..12。"""
    from core.feed import select_new

    items = [
        make_item(
            f"paper-{number}", f"2026-12-09T06:{number:02d}:00+08:00",
            source="hf_papers", engagement=number,
        )
        for number in range(1, 13)
    ]

    selected = select_new(items, set(), NOW)

    assert len(selected) == 10
    assert [item.engagement for item in selected] == [3, 4, 5, 6, 7, 8, 9, 10, 11, 12]


def test_b4_merge_feed_retains_boundary_and_existing_duplicate():
    """依據：規格第 5 輪 B4；手算：72h 界線是 12/6 07:00；X 留、Y 差 1 秒被刪，A' 重複，排序 C、舊A、X。"""
    from core.feed import merge_feed

    x = make_entry("X", "2026-12-06T07:00:00+08:00", score=5)
    y = make_entry("Y", "2026-12-06T06:59:59+08:00")
    a = make_entry("舊A", "2026-12-09T05:00:00+08:00", url="https://ex.com/a")
    c = make_entry("C", "2026-12-09T06:40:00+08:00", score=7)
    new_a = make_entry("新A", "2026-12-09T05:00:00+08:00", url="https://ex.com/a?utm_source=z")

    result = merge_feed([x, y, a], [c, new_a], NOW)

    assert [entry["title"] for entry in result] == ["C", "舊A", "X"]
    assert result == [c, a, x]


def test_b5_merge_feed_breaks_time_ties_by_score():
    """依據：規格第 5 輪 B5；手算：兩筆同為 12/9 06:00，時間相同時 8 分先於 3 分。"""
    from core.feed import merge_feed

    low = make_entry("低分", "2026-12-09T06:00:00+08:00", score=3)
    high = make_entry("高分", "2026-12-09T06:00:00+08:00", score=8)

    assert merge_feed([low], [high], NOW) == [high, low]


@pytest.mark.parametrize("function_name", ["feed_window", "select_new", "merge_feed"])
def test_feed_functions_reject_naive_now(function_name):
    """依據：規格第 5 輪 B1、B2、B4 及 B 節 naive 條款；手算：now 無 UTC 位移，三個時間入口皆拋 ValueError。"""
    import core.feed as feed

    naive = datetime(2026, 12, 9, 7)
    with pytest.raises(ValueError):
        if function_name == "feed_window":
            feed.feed_window(naive)
        elif function_name == "select_new":
            feed.select_new([], set(), naive)
        else:
            feed.merge_feed([], [], naive)


def test_entry_to_dict_keys_values_and_related_conversion():
    """依據：規格第 5 輪 B（entry_to_dict，未編號）；手算：9 個指定鍵逐一取 entry/item/keywords，2 組 related 轉成 2 個字典。"""
    from core.feed import entry_to_dict

    item = make_item("英文標題", "2026-12-09T06:40:00+08:00", url="https://ex.com/c")
    entry = DigestEntry(
        title="中文標題", summary="中文摘要", url="https://ex.com/c",
        category="研究", score=7,
        related=(("https://ex.com/related-1", "rss:openai"), ("https://ex.com/related-2", "hn")),
    )

    result = entry_to_dict(entry, item, ["AI", "模型"])

    assert result == {
        "title": "中文標題",
        "summary": "中文摘要",
        "url": "https://ex.com/c",
        "category": "研究",
        "score": 7,
        "source": "hn",
        "published_at": "2026-12-09T06:40:00+08:00",
        "keywords": ["AI", "模型"],
        "related": [
            {"url": "https://ex.com/related-1", "source": "rss:openai"},
            {"url": "https://ex.com/related-2", "source": "hn"},
        ],
    }
    assert isinstance(result["keywords"], list)


def test_entry_to_dict_empty_related_is_a_list():
    """依據：規格第 5 輪 B（entry_to_dict，未編號）；手算：預設 related 空 tuple 有 0 組，轉換後是空 list。"""
    from core.feed import entry_to_dict

    item = make_item("c", "2026-12-09T06:40:00+08:00")
    entry = DigestEntry("中文標題", "中文摘要", item.url, "研究", 7)

    assert entry_to_dict(entry, item, [])["related"] == []
