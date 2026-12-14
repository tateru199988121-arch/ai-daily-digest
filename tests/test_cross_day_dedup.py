"""跨日主題去重與標題避重測試：避免連續兩天同一事件當頭條。"""

import json

from cli.podcast import (
    _is_follow_up,
    build_seo_episode_title,
    load_previous_topics,
    select_podcast_entries,
)


def _prev_topics(tmp_path):
    prev_issue = {
        "date": "2026-12-13",
        "entries": [
            {"title": "OpenAI 發表 GPT-6.3 Astra，主打自主 AI 代理", "score": 9, "url": "https://ex.com/a1"},
            {"title": "GPT-6 進化帶動 AI 代理新開源專案", "score": 8, "url": "https://ex.com/a2"},
            {"title": "數學推理模型突破", "score": 8, "url": "https://ex.com/a3"},
        ],
    }
    (tmp_path / "2026-12-13.json").write_text(json.dumps(prev_issue, ensure_ascii=False), encoding="utf-8")
    return load_previous_topics("2026-12-14", tmp_path)


def test_load_previous_topics_collects_phrases(tmp_path):
    prev = _prev_topics(tmp_path)
    assert prev["phrases"]
    assert "gpt-6.3" in prev["entities"] or "astra" in prev["entities"]


def test_follow_up_detection(tmp_path):
    prev = _prev_topics(tmp_path)
    assert _is_follow_up("GPT-6.3 Astra 在影片創作與 3D 建模表現驚人", prev)
    assert not _is_follow_up("GitHub 熱門 AI 專案：n8n 累積 21 萬顆星", prev)
    assert not _is_follow_up("任何標題", None)


def test_selection_penalizes_follow_up(tmp_path):
    prev = _prev_topics(tmp_path)
    issue = {
        "date": "2026-12-14",
        "_prev_topics": prev,
        "entries": [
            {"title": "GPT-6.3 Astra 在影片創作與 3D 建模表現驚人", "score": 9, "url": "https://ex.com/f1", "source": "rss:x"},
            {"title": "OpenAI 發表 GPT-6.3 Astra，緊追 Anthropic", "score": 9, "url": "https://ex.com/f2", "source": "rss:x"},
            {"title": "GitHub 熱門 AI 專案：n8n 工作流自動化", "score": 8, "url": "https://ex.com/n1", "source": "github_ai"},
            {"title": "Midjourney V9 推論模式登場", "score": 8, "url": "https://ex.com/n2", "source": "rss:y"},
            {"title": "開源模型授權新政策", "score": 8, "url": "https://ex.com/n3", "source": "rss:y"},
            {"title": "晶片供應鏈新動態", "score": 8, "url": "https://ex.com/n4", "source": "rss:y"},
        ],
    }
    picked = select_podcast_entries(issue)
    urls = [e["url"] for e in picked]
    # 後續報導被降權：新主題入選，後續報導或被擠出、或排在新主題之後
    assert "https://ex.com/n1" in urls
    if "https://ex.com/f1" in urls:
        assert urls.index("https://ex.com/n1") < urls.index("https://ex.com/f1")
    by_url = {e["url"]: e for e in issue["entries"]}
    assert by_url["https://ex.com/f1"].get("_follow_up")
    assert by_url["https://ex.com/f2"].get("_follow_up")
    assert not by_url["https://ex.com/n1"].get("_follow_up")


def test_title_avoids_yesterday_framing(tmp_path):
    prev = _prev_topics(tmp_path)
    picked = [
        {"title": "GitHub 熱門 AI 專案：n8n 工作流自動化", "url": "https://ex.com/n1"},
        {"title": "GPT-6.3 Astra 在影片創作與 3D 建模表現驚人", "url": "https://ex.com/f1", "_follow_up": True},
        {"title": "Midjourney V9 推論模式登場", "url": "https://ex.com/n2"},
    ]
    title = build_seo_episode_title(
        "2026-12-14",
        picked,
        ai_title="GPT-6.3 Astra 震撼登場、自主 AI 代理與資安危機",
        prev_topics=prev,
    )
    assert "震撼登場" not in title
    assert "n8n" in title
    # 非後續主題的 AI 標題不受影響
    ok_title = build_seo_episode_title(
        "2026-12-14",
        picked,
        ai_title="n8n 破 21 萬星、Midjourney V9 推論模式",
        prev_topics=prev,
    )
    assert "n8n" in ok_title
