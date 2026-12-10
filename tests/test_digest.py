"""core/digest.py 的規格測試。"""

from datetime import date


def test_render_digest_spec_example_five_entries():
    """對應需求：「整理成日報」「有什麼消息」「抓到最近關鍵字的東西」「有什麼可以學習的東西」。
    期望值：5 則 entries（score 9、8、7、5、3；後兩則 category 分別為「研究」「開發工具」）：
    1. 五個區塊標題依序出現（# AI 每日日報 2026-12-09 → 今日三大重點 → 其他消息 → 今日關鍵字 → 今天可以學什麼）。
    2. score 9、8、7 三則出現在「今日三大重點」區塊內；score 5、3 出現在「其他消息」區塊內並有對應 ### 小節。
    3. 5 個 url 都出現，且 5 個標題依序出現。
    4. keywords 空時出現「（今天沒有明顯上升的關鍵字）」；learn=None 時出現「（今天沒有推薦）」。
    """
    from core.digest import render_digest
    from core.models import DigestEntry

    entries = [
        DigestEntry("標題一", "摘要一", "https://example.com/1", "新模型", 9),
        DigestEntry("標題二", "摘要二", "https://example.com/2", "產業", 8),
        DigestEntry("標題三", "摘要三", "https://example.com/3", "應用", 7),
        DigestEntry("標題四", "摘要四", "https://example.com/4", "研究", 5),
        DigestEntry("標題五", "摘要五", "https://example.com/5", "開發工具", 3),
    ]

    md = render_digest(
        issue_date=date(2026, 12, 9),
        entries=entries,
        keywords=[],
        learn=None,
    )

    h_title = md.index("# AI 每日日報 2026-12-09")
    h_top3 = md.index("## 🔥 今日三大重點")
    h_other = md.index("## 📰 其他消息")
    h_kw = md.index("## 📈 今日關鍵字")
    h_learn = md.index("## 🎓 今天可以學什麼")
    assert h_title < h_top3 < h_other < h_kw < h_learn

    top3_section = md[h_top3:h_other]
    other_section = md[h_other:h_kw]
    kw_section = md[h_kw:h_learn]
    learn_section = md[h_learn:]

    for entry in entries[:3]:
        assert entry.title in top3_section
        assert entry.url in top3_section

    for entry in entries[3:]:
        assert entry.title in other_section
        assert entry.url in other_section
        assert f"### {entry.category}" in other_section

    for entry in entries:
        assert entry.url in md

    title_positions = [md.index(entry.title) for entry in entries]
    assert title_positions == sorted(title_positions)

    assert "（今天沒有明顯上升的關鍵字）" in kw_section
    assert "（今天沒有推薦）" in learn_section


def test_render_digest_with_keywords_and_learning():
    """對應需求：「抓到最近關鍵字的東西」「有什麼可以學習的東西」。
    期望值：提供 keywords 與 learn 時，關鍵字出現在「今日關鍵字」區塊，
    learn 的標題與 url 出現在「今天可以學什麼」區塊，且不出現空狀態預設文字。
    """
    from core.digest import render_digest
    from core.models import DigestEntry

    learn_entry = DigestEntry(
        title="Transformer 注意力機制圖解",
        summary="一步步拆解 KV Cache 與 FlashAttention",
        url="https://example.com/learn-kv",
        category="研究",
        score=6,
    )
    entries = [
        DigestEntry("新聞 A", "摘要 A", "https://example.com/a", "新模型", 9),
        learn_entry,
    ]

    md = render_digest(
        issue_date=date(2026, 12, 9),
        entries=entries,
        keywords=["GPT-6", "agent"],
        learn=learn_entry,
    )

    h_kw = md.index("## 📈 今日關鍵字")
    h_learn = md.index("## 🎓 今天可以學什麼")
    kw_section = md[h_kw:h_learn]
    learn_section = md[h_learn:]

    assert "GPT-6" in kw_section
    assert "agent" in kw_section
    assert "（今天沒有明顯上升的關鍵字）" not in kw_section

    assert learn_entry.title in learn_section
    assert learn_entry.url in learn_section
    assert "（今天沒有推薦）" not in learn_section


def test_render_digest_tie_score_preserves_input_order_and_empty_entries():
    """對應需求：「整理成日報」（同分依輸入順序與空清單邊界）。
    期望值：4 則同為 score=5 時，輸入順序前 3 則進入「今日三大重點」，第 4 則進入「其他消息」；
    entries 為空時仍產出五個完整區塊與空狀態文字。
    """
    from core.digest import render_digest
    from core.models import DigestEntry

    tied = [
        DigestEntry("同分一", "摘要", "https://example.com/t1", "產業", 5),
        DigestEntry("同分二", "摘要", "https://example.com/t2", "產業", 5),
        DigestEntry("同分三", "摘要", "https://example.com/t3", "產業", 5),
        DigestEntry("同分四", "摘要", "https://example.com/t4", "研究", 5),
    ]
    md_tied = render_digest(date(2026, 12, 9), tied, [], None)
    top3_section = md_tied[md_tied.index("## 🔥 今日三大重點") : md_tied.index("## 📰 其他消息")]
    other_section = md_tied[md_tied.index("## 📰 其他消息") : md_tied.index("## 📈 今日關鍵字")]

    assert "同分一" in top3_section
    assert "同分二" in top3_section
    assert "同分三" in top3_section
    assert "同分四" not in top3_section
    assert "同分四" in other_section

    md_empty = render_digest(date(2026, 12, 9), [], [], None)
    assert "# AI 每日日報 2026-12-09" in md_empty
    assert "## 🔥 今日三大重點" in md_empty
    assert "## 📰 其他消息" in md_empty
    assert "（今天沒有明顯上升的關鍵字）" in md_empty
    assert "（今天沒有推薦）" in md_empty
