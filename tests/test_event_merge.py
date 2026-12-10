"""端到端事件合併、日報渲染與 JSON 輸出測試（對應 docs/介面規格-第4輪.md 範例 4）。"""

import json
from datetime import date, datetime, timezone
from pathlib import Path

import cli.digest as cli_digest
from core.analysis import Analysis
from core.digest import render_digest
from core.digest_json import digest_to_dict
from core.events import event_links, merge_event_results
from core.models import DigestEntry, Item
from core.trending import count_keywords
from llm.agy import AgySummarizer
from llm.summarizer import FakeSummarizer


def _nano_banana_items_spec_order() -> list[Item]:
    """依規格範例 3／4 所列順序：techcrunch(16:00Z), google(15:00Z), deepmind(14:20Z), hn(13:00Z) + 無關新聞。"""
    return [
        Item(
            "rss:techcrunch_ai",
            "https://techcrunch.com/2026/12/08/nano-banana-3",
            "Google launches Nano Banana 3",
            datetime(2026, 12, 8, 16, 0, tzinfo=timezone.utc),
        ),
        Item(
            "rss:google_ai",
            "https://blog.google/technology/ai/nano-banana-3",
            "Introducing Nano Banana 3",
            datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc),
        ),
        Item(
            "rss:deepmind",
            "https://deepmind.google/discover/blog/nano-banana-3",
            "Nano Banana 3 from DeepMind",
            datetime(2026, 12, 8, 14, 20, tzinfo=timezone.utc),
        ),
        Item(
            "hn",
            "https://news.ycombinator.com/item?id=43000001",
            "Show HN / Nano Banana 3 discussion",
            datetime(2026, 12, 8, 13, 0, tzinfo=timezone.utc),
        ),
        Item(
            "rss:openai",
            "https://openai.com/index/other-news",
            "Unrelated OpenAI update",
            datetime(2026, 12, 8, 17, 0, tzinfo=timezone.utc),
        ),
    ]


def test_merge_event_results_spec_example_4_exact_order():
    """對應規格範例 4（純合併規則精確順序）：
    輸入依序為 techcrunch(16:00Z, 9分)、google(15:00Z, 7分)、deepmind(14:20Z, 8分)、
    hn(13:00Z, 6分) 與 1 則無關新聞；links 1→0、2→0、3→2；
    keywords 分別 ["Nano Banana 3","Google"]、["nano banana 3","圖層"]、
    ["Google","DeepMind"]、["影像"]：
    - 合併後只有 2 則。
    - Nano Banana 3 代表為 deepmind（官方 0 級且 14:20Z 早於 google 15:00Z）、score=9。
    - related 依原索引順序為 (techcrunch, google, hn)。
    - keywords 合併去重前 4 個 → ["Nano Banana 3","Google","圖層","DeepMind"]。
    - count_keywords 中 "Nano Banana 3" 只算 1。
    - learn 指向被合併掉的 index 0（techcrunch），改指向 deepmind 代表。
    """
    items = _nano_banana_items_spec_order()
    entries = [
        DigestEntry("TC NB3", "TC 摘要", items[0].url, "新模型", 9),
        DigestEntry("Google NB3", "Google 摘要", items[1].url, "新模型", 7),
        DigestEntry("DeepMind NB3", "DeepMind 摘要", items[2].url, "新模型", 8),
        DigestEntry("HN NB3", "HN 摘要", items[3].url, "產業", 6),
        DigestEntry("OpenAI 其他", "其他摘要", items[4].url, "開發工具", 5),
    ]
    per_item = [
        ["Nano Banana 3", "Google"],
        ["nano banana 3", "圖層"],
        ["Google", "DeepMind"],
        ["影像"],
        ["OpenAI", "SDK"],
    ]
    raw = {
        "items": [
            {"id": 0, "same_event_as": None},
            {"id": 1, "same_event_as": 0},
            {"id": 2, "same_event_as": 0},
            {"id": 3, "same_event_as": 2},
            {"id": 4, "same_event_as": None},
        ]
    }
    links = event_links(raw, len(items))
    learn_orig = DigestEntry("TC NB3", "動手試用步驟，約 10 分鐘", items[0].url, "新模型", 9)

    merged_rows, merged_learn = merge_event_results(
        items, entries, per_item, learn_orig, links, learn_index=0
    )

    assert len(merged_rows) == 2
    nb_entry, nb_item, nb_keywords = merged_rows[0]
    assert nb_entry.url == "https://deepmind.google/discover/blog/nano-banana-3"
    assert nb_item.source == "rss:deepmind"
    assert nb_entry.score == 9
    assert nb_entry.related == (
        ("https://techcrunch.com/2026/12/08/nano-banana-3", "rss:techcrunch_ai"),
        ("https://blog.google/technology/ai/nano-banana-3", "rss:google_ai"),
        ("https://news.ycombinator.com/item?id=43000001", "hn"),
    )
    assert nb_keywords == ["Nano Banana 3", "Google", "圖層", "DeepMind"]
    assert count_keywords([row[2] for row in merged_rows])["Nano Banana 3"] == 1
    assert merged_learn == DigestEntry(
        "DeepMind NB3",
        "動手試用步驟，約 10 分鐘",
        "https://deepmind.google/discover/blog/nano-banana-3",
        "新模型",
        9,
    )


def test_end_to_end_digest_from_items_with_fake_run_spec_example_4():
    """對應規格範例 4（端到端用假 run 經由 cli.digest）：
    dedupe 依 published_at 由早到晚排成 [hn(13:00Z), deepmind(14:20Z), google(15:00Z),
    techcrunch(16:00Z), openai(17:00Z)]；假 run 回傳 links 1→0、2→0、3→2，
    importance 9、7、8、6，keywords 依序給 4 組，learn 指向被合併掉的 id=0（hn）：
    - 合併後日報只有 2 則。
    - Nano Banana 3 代表為 deepmind（官方 0 級且 14:20Z 早於 google 15:00Z）、score=9。
    - related 為 dedupe 後原索引順序 (hn, google, techcrunch)，涵蓋其餘三家網址。
    - keywords 為 ["Nano Banana 3","Google","圖層","DeepMind"]，count_keywords 計數為 1。
    - learn 改指向 deepmind 代表且保留 how。
    - Markdown 含「  另見：」與三家來源連結，且不出現被合併掉的標題。
    """
    items = _nano_banana_items_spec_order()
    prompts: list[str] = []

    def fake_run(prompt: str) -> str:
        prompts.append(prompt)
        data = json.loads(prompt.split("輸入資料：\n", 1)[1])
        assert [row["source"] for row in data] == [
            "hn",
            "rss:deepmind",
            "rss:google_ai",
            "rss:techcrunch_ai",
            "rss:openai",
        ]
        response = {
            "items": [
                {
                    "id": 0,
                    "title_zh": "HN 熱議 Nano Banana 3",
                    "summary_zh": "HN 開發者討論。",
                    "category": "產業",
                    "importance": 9,
                    "keywords": ["Nano Banana 3", "Google"],
                    "same_event_as": None,
                },
                {
                    "id": 1,
                    "title_zh": "DeepMind 發表 Nano Banana 3",
                    "summary_zh": "DeepMind 正式發表新一代影像模型。支援多圖層控制。",
                    "category": "新模型",
                    "importance": 7,
                    "keywords": ["nano banana 3", "圖層"],
                    "same_event_as": 0,
                },
                {
                    "id": 2,
                    "title_zh": "Google AI 介紹 Nano Banana 3",
                    "summary_zh": "Google AI 說明新能力。",
                    "category": "新模型",
                    "importance": 8,
                    "keywords": ["Google", "DeepMind"],
                    "same_event_as": 0,
                },
                {
                    "id": 3,
                    "title_zh": "TechCrunch 報導 Nano Banana 3",
                    "summary_zh": "媒體報導 Nano Banana 3。",
                    "category": "新模型",
                    "importance": 6,
                    "keywords": ["影像"],
                    "same_event_as": 2,
                },
                {
                    "id": 4,
                    "title_zh": "OpenAI 無關更新",
                    "summary_zh": "另一則無關新聞。",
                    "category": "開發工具",
                    "importance": 5,
                    "keywords": ["OpenAI", "SDK"],
                    "same_event_as": None,
                },
            ],
            "learn": {"id": 0, "how": "開啟官方範例試畫圖層，約 10 分鐘"},
        }
        return json.dumps(response, ensure_ascii=False)

    rows, rising, learn = cli_digest._analyze_items(
        date(2026, 12, 9), items, AgySummarizer(run=fake_run), {}
    )
    assert len(prompts) == 1
    assert "same_event_as" in prompts[0]
    assert len(rows) == 2

    nb_entry, nb_item, nb_keywords = rows[0]
    assert nb_entry.url == "https://deepmind.google/discover/blog/nano-banana-3"
    assert nb_item.source == "rss:deepmind"
    assert nb_entry.score == 9
    assert nb_entry.related == (
        ("https://news.ycombinator.com/item?id=43000001", "hn"),
        ("https://blog.google/technology/ai/nano-banana-3", "rss:google_ai"),
        ("https://techcrunch.com/2026/12/08/nano-banana-3", "rss:techcrunch_ai"),
    )
    assert nb_keywords == ["Nano Banana 3", "Google", "圖層", "DeepMind"]
    assert count_keywords([row[2] for row in rows])["Nano Banana 3"] == 1
    assert rising == []

    assert learn is not None
    assert learn.url == "https://deepmind.google/discover/blog/nano-banana-3"
    assert learn.title == "DeepMind 發表 Nano Banana 3"
    assert learn.summary == "開啟官方範例試畫圖層，約 10 分鐘"
    assert learn.score == 9

    markdown = cli_digest.digest_from_items(
        date(2026, 12, 9), items, AgySummarizer(run=fake_run), {}
    )
    assert "DeepMind 發表 Nano Banana 3" in markdown
    assert "HN 熱議 Nano Banana 3" not in markdown
    assert "TechCrunch 報導 Nano Banana 3" not in markdown
    assert (
        "  另見：[Hacker News](https://news.ycombinator.com/item?id=43000001)"
        "、[google_ai](https://blog.google/technology/ai/nano-banana-3)"
        "、[techcrunch_ai](https://techcrunch.com/2026/12/08/nano-banana-3)"
    ) in markdown


def test_render_digest_related_source_names_and_empty_related():
    """推導：驗證 4 種來源名轉換規則與無 related 時不印「另見：」。"""
    with_related = DigestEntry(
        title="重大發布",
        summary="事件摘要。",
        url="https://deepmind.google/post",
        category="新模型",
        score=9,
        related=(
            ("https://tc.example/1", "rss:techcrunch_ai"),
            ("https://hn.example/2", "hn"),
            ("https://hf.example/3", "hf_papers"),
            ("https://x.com/user/4", "x"),
        ),
    )
    without_related = DigestEntry(
        title="單一來源",
        summary="獨立摘要。",
        url="https://example.com/single",
        category="研究",
        score=7,
    )
    md = render_digest(date(2026, 12, 9), [with_related, without_related], [], None)
    assert (
        "- [重大發布](https://deepmind.google/post)\n"
        "  事件摘要。\n"
        "  另見：[techcrunch_ai](https://tc.example/1)、[Hacker News](https://hn.example/2)"
        "、[HF Papers](https://hf.example/3)、[X](https://x.com/user/4)"
    ) in md
    assert md.count("另見：") == 1


def test_digest_json_includes_related_list_and_empty_list():
    """推導：規格第 4 節要求 JSON 每個 entry 都有 related 陣列（無則空陣列）。"""
    dt = datetime(2026, 12, 8, 14, 20, tzinfo=timezone.utc)
    item1 = Item("rss:deepmind", "https://deepmind.google/nb3", "NB3", dt)
    entry1 = DigestEntry(
        "DeepMind NB3",
        "摘要一",
        item1.url,
        "新模型",
        9,
        related=(
            ("https://techcrunch.com/nb3", "rss:techcrunch_ai"),
            ("https://news.ycombinator.com/item?id=1", "hn"),
        ),
    )
    item2 = Item("rss:openai", "https://openai.com/other", "Other", dt)
    entry2 = DigestEntry("OpenAI", "摘要二", item2.url, "產業", 5)

    doc = digest_to_dict(
        date(2026, 12, 9),
        [(entry1, item1, ["Nano Banana 3"]), (entry2, item2, ["OpenAI"])],
        [],
        None,
        {},
        datetime(2026, 12, 8, 23, 0, tzinfo=timezone.utc),
    )
    assert doc["entries"][0]["related"] == [
        {"url": "https://techcrunch.com/nb3", "source": "rss:techcrunch_ai"},
        {"url": "https://news.ycombinator.com/item?id=1", "source": "hn"},
    ]
    assert doc["entries"][1]["related"] == []


def test_fake_summarizer_path_keeps_items_unmerged():
    """推導：FakeSummarizer 路徑無 links，5 則皆自成一組且不出現「另見」。"""
    items = _nano_banana_items_spec_order()
    rows, _, _ = cli_digest._analyze_items(date(2026, 12, 9), items, FakeSummarizer(), {})
    assert len(rows) == 5
    assert all(row[0].related == () for row in rows)


def test_prompt_mentions_same_event_as():
    """推導：prompts/digest.md 需含 same_event_as 與較小 id 說明。"""
    prompt_text = (
        Path(__file__).resolve().parent.parent / "prompts" / "digest.md"
    ).read_text(encoding="utf-8")
    assert "same_event_as" in prompt_text
    assert "id 較小" in prompt_text


def test_custom_analyzer_without_run_attribute_merges_events():
    """推導：不依賴 summarizer.run，只要 analyze 回傳帶 same_event_as 的 Analysis 即可合併事件並以網址對應 learn。"""
    items = _nano_banana_items_spec_order()[:2]

    class AnalyzeOnlySummarizer:
        def analyze(self, selected: list[Item]):
            # dedupe 排序後：index 0 是 google_ai(15:00Z)，index 1 是 techcrunch_ai(16:00Z)
            e0 = DigestEntry("Google NB3", "Google 摘要", selected[0].url, "新模型", 7)
            e1 = DigestEntry("TC NB3", "TC 摘要", selected[1].url, "新模型", 9)
            learn = DigestEntry("TC NB3", "動手步驟，約 5 分鐘", selected[1].url, "新模型", 9)
            return [Analysis(e0, ["Google"], None), Analysis(e1, ["NB3"], 0)], learn

    rows, _, learn = cli_digest._analyze_items(
        date(2026, 12, 9), items, AnalyzeOnlySummarizer(), {}
    )
    assert len(rows) == 1
    entry, item, kws = rows[0]
    assert item.source == "rss:google_ai"
    assert entry.score == 9
    assert entry.related == (("https://techcrunch.com/2026/12/08/nano-banana-3", "rss:techcrunch_ai"),)
    assert kws == ["Google", "NB3"]
    assert learn == DigestEntry(
        "Google NB3",
        "動手步驟，約 5 分鐘",
        "https://blog.google/technology/ai/nano-banana-3",
        "新模型",
        9,
    )
