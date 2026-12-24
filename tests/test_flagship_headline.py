"""旗艦模型發表保底頭條（2026-12-24）：GPT-Ada 被中文版選稿擠掉的迴歸測試。

初版由 Muse 提供，審查後補強。期望值依需求原文：「旗艦模型必進中文頭條」「標題只是拿旗艦
模型做比較不算」「同一模型多則重複只保一則」「一天有 4 個以上旗艦發表時不會佔滿整集」
「昨天報過的不再保底」「四語都不能壞」。
"""

import json
from pathlib import Path

import pytest

from cli import podcast
from cli.podcast import (
    _flagship_key,
    _is_flagship_release,
    generate_podcast_for_issue,
    load_previous_topics,
    select_podcast_entries,
)

LANGS = ["zh-TW", "ja", "ko", "en"]
FIXTURE = Path(__file__).parent / "fixtures" / "flagship_2026-12-22.json"


def _entry(title, score, source="rss:techcrunch_ai", url=None, published="2026-12-22T01:00:00+00:00"):
    return {
        "title": title,
        "score": score,
        "source": source,
        "url": url or f"https://example.com/{title}",
        "published_at": published,
        "related": [],
    }


def _filler(count, score=9):
    return [
        _entry(f"重大新聞第{i}則", score, source="rss:theverge_ai",
               published=f"2026-12-22T{i:02d}:00:00+00:00")
        for i in range(1, count + 1)
    ]


def _keys(entries):
    return [_flagship_key(e["title"]) for e in entries if _flagship_key(e["title"])]


@pytest.mark.parametrize(
    "title, key",
    [
        ("OpenAI 向企業有限度開放未公開的內部模型 GPT-Ada", "gpt-ada"),
        ("OpenAI 尋找合作夥伴來測試尚未發布的強大 AI 模型 GPT-Ada", "gpt-ada"),
        ("OpenAI 發表 Voyager 計畫，開放特定企業搶先使用首款 GPT-Ada 模型", "gpt-ada"),
        ("OpenAI 推出 GPT-Ada模型", "gpt-ada"),  # 中文緊貼模型名
        ("OpenAI 在 Daybreak 推出 GPT-6.2 Cyber 與資安關鍵模型", "gpt-6.2"),
        ("OpenAI launches GPT-6.", "gpt-6"),
        ("Anthropic 推出 Claude Opus 5.6 與 Sonnet 5.6，改善編碼與分析效能", "claude 5.6"),
        ("Anthropic 推出 Claude 5.6 Sonnet 與 Opus 模型", "claude 5.6"),
        ("Google 發布 Gemini 4.0 Pro", "gemini 4"),
        # 被拿來比較的模型不算，發表的那個才算
        ("Google 推出 Gemini 5 超越 OpenAI GPT-6.2", "gemini 5"),
        ("Anthropic 推出效能超越前代的 Claude Opus 6", "claude 6"),
        # 模型名開頭、實驗室寫在後面
        ("GPT-7 正式登場，OpenAI 稱最強模型", "gpt-7"),
        ("Claude Opus 6 發布：Anthropic 主打代理", "claude 6"),
        ("「Gemini 5」亮相，Google 全面換代", "gemini 5"),
    ],
)
def test_flagship_release_titles(title, key):
    assert _flagship_key(title) == key


@pytest.mark.parametrize(
    "title",
    [
        "GPT-Ada 協助物理學家推進數十年未解的難題",  # 不是發表
        "OpenAI的AI代理被要求優化晶片時試圖維護自身存在",
        "Google發表Gemini Helium，效能超越Hydrogen模型",  # 沒有版本號的效率級代號
        "Meta開放Muse即時語音模型，語音評測與Gemini 4 Live同分",
        "Google 合作夥伴推出語音模型，評測與 Gemini 4 Live 同分",
        "微軟推出新模型，成本低於 OpenAI GPT-6.2",
        "DeepSeek 發布 V5，跑分超越 OpenAI GPT-6",
        "新創發表新模型，效能比 OpenAI GPT-6 更好",
        "DeepSeek releases V5 that beats OpenAI GPT-6",
        "新創推出搭載 OpenAI GPT-6 的客服工具",
        "新創發表 OpenAI GPT-6 級的開源模型",
        "Anthropic 宣布 Claude Opus 5.6 降價",
        "Anthropic 推出「Claude 3D Builds」，支援透過對話進行 3D 物件設計",
        "OpenAI 推出 GPT-powered 搜尋功能",
        "微軟開放 Copilot 使用 GPT-6.2，與 OpenAI 續約",  # 模型不在開頭、實驗室在後
    ],
)
def test_titles_that_only_mention_a_flagship(title):
    assert _flagship_key(title) is None


def test_low_score_is_not_guaranteed():
    assert not _is_flagship_release(_entry("OpenAI 推出 GPT-Ada", 7))
    assert _is_flagship_release(_entry("OpenAI 推出 GPT-Ada", 8))


@pytest.mark.parametrize("lang", LANGS)
def test_flagship_leads_even_when_crowded(lang):
    """10 分新聞再多、又有合報，8 分的旗艦發表仍是第一則。"""
    crowd = _filler(10, score=10)
    for entry in crowd:
        entry["related"] = [{}, {}]
    flagship = _entry("OpenAI 推出 GPT-Ada", 8, source="rss:kr_aitimes")
    picked = select_podcast_entries({"entries": crowd + [flagship]}, lang=lang)
    assert picked[0]["title"] == "OpenAI 推出 GPT-Ada"
    assert len(picked) == 9


@pytest.mark.parametrize("lang", LANGS)
def test_same_model_reported_many_times_takes_one_slot(lang):
    entries = [
        _entry("OpenAI 向企業有限度開放未公開的內部模型 GPT-Ada", 8, source="rss:kr_aitimes"),
        _entry("OpenAI 尋找合作夥伴來測試尚未發布的模型 GPT-Ada", 8),
        _entry("OpenAI 推出 GPT-Ada模型", 9, source="rss:openai"),
        _entry("Anthropic 推出 Claude Opus 5.6", 8),
        _entry("Anthropic 推出 Claude 5.6 Sonnet", 8, source="rss:openai"),
    ] + _filler(9)
    picked = select_podcast_entries({"entries": entries}, lang=lang)
    assert sorted(_keys(picked)) == ["claude 5.6", "gpt-ada"]
    assert len(picked) == 9


@pytest.mark.parametrize("lang", LANGS)
def test_both_title_orders_of_one_launch_take_one_slot(lang):
    entries = [
        _entry("GPT-7 正式登場，OpenAI 稱最強模型", 8),
        _entry("OpenAI 推出 GPT-7", 9, source="rss:openai"),
    ] + _filler(9)
    picked = select_podcast_entries({"entries": entries}, lang=lang)
    assert _keys(picked) == ["gpt-7"]


@pytest.mark.parametrize("lang", LANGS)
def test_many_launches_do_not_fill_the_episode(lang):
    """一天 6 個旗艦發表：最多保底 3 個，其餘照原始分數競爭。"""
    launches = [
        _entry("OpenAI 推出 GPT-7", 8),
        _entry("Anthropic 推出 Claude Opus 6", 8),
        _entry("Google 推出 Gemini 5", 8),
        _entry("xAI 推出 Grok 5", 8),
        _entry("Meta 推出 Llama 5", 8),
        _entry("OpenAI 推出 GPT-Ada", 8),
    ]
    picked = select_podcast_entries({"entries": launches + _filler(12)}, lang=lang)
    assert len(picked) == 9
    assert len(_keys(picked)) == 3
    assert _keys(picked[:3]) == _keys(picked)  # 保底的排在頭條


@pytest.mark.parametrize("lang", LANGS)
def test_extra_launches_still_compete_on_score(lang):
    launches = [
        _entry(title, 9)
        for title in ("OpenAI 推出 GPT-7", "Anthropic 推出 Claude Opus 6",
                      "Google 推出 Gemini 5", "xAI 推出 Grok 5")
    ]
    picked = select_podcast_entries({"entries": launches}, lang=lang)
    assert len(picked) == 4


def _write_history(root: Path, date: str, lang: str | None, titles: list[str]) -> None:
    """寫前一天的日報；lang 不為 None 時再寫該語言實際播出紀錄。"""
    entries = [_entry(title, 9, url=f"https://ex.com/{date}/{i}") for i, title in enumerate(titles)]
    (root / f"{date}.json").write_text(json.dumps({"date": date, "entries": entries}), encoding="utf-8")
    if lang is not None:
        podcast_dir = root / "podcast"
        podcast_dir.mkdir(exist_ok=True)
        meta = {"picked_urls": [e["url"] for e in entries]}
        stem = podcast._podcast_stem(date, lang)
        (podcast_dir / f"{stem}.json").write_text(json.dumps(meta), encoding="utf-8")


def _pick_today(root: Path, lang: str, today: list[dict]):
    prev = load_previous_topics("2026-12-22", root, lang=lang, podcast_dir=root / "podcast")
    return select_podcast_entries({"entries": today, "_prev_topics": prev}, lang=lang)


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("day", ["2026-12-21", "2026-12-20"])
def test_model_aired_recently_is_not_guaranteed_again(tmp_path, lang, day):
    """換一種說法、主題詞重疊很低，仍認得是同一個模型。"""
    _write_history(tmp_path, day, lang, ["OpenAI 向企業有限度開放未公開的內部模型 GPT-Ada"])
    today = [_entry("OpenAI 尋找夥伴測試尚未發布的 GPT-Ada", 8)] + _filler(9)
    picked = _pick_today(tmp_path, lang, today)
    assert "gpt-ada" not in _keys(picked)  # 9 則 9 分新聞排在它前面


@pytest.mark.parametrize("record", ["left_out", "no_episode_that_day", "only_korean_aired"])
def test_model_not_aired_in_this_language_stays_guaranteed(tmp_path, record):
    """日報有、但中文版沒播（12/22 的實況，或整天缺播），中文版隔天仍要保底。"""
    _write_history(tmp_path, "2026-12-18", "zh-TW", ["舊聞"])
    if record == "only_korean_aired":
        _write_history(tmp_path, "2026-12-21", "ko", ["OpenAI 推出 GPT-Ada"])
    else:
        _write_history(tmp_path, "2026-12-21", None, ["OpenAI 推出 GPT-Ada"])
    if record != "no_episode_that_day":
        (tmp_path / "podcast" / "2026-12-21.json").write_text('{"picked_urls": []}', encoding="utf-8")
    today = [_entry("OpenAI 推出 GPT-Ada 正式版", 8)] + _filler(9)
    picked = _pick_today(tmp_path, "zh-TW", today)
    assert picked[0]["title"] == "OpenAI 推出 GPT-Ada 正式版"


@pytest.mark.parametrize("lang", LANGS)
def test_without_any_episode_record_the_digest_counts_as_reported(tmp_path, lang):
    _write_history(tmp_path, "2026-12-21", None, ["OpenAI 推出 GPT-Ada"])
    today = [_entry("OpenAI 推出 GPT-Ada 正式版", 8)] + _filler(9)
    assert "gpt-ada" not in _keys(_pick_today(tmp_path, lang, today))


def test_aired_non_release_news_does_not_block_the_launch(tmp_path):
    _write_history(tmp_path, "2026-12-21", "zh-TW", ["GPT-Ada 協助物理學家推進難題"])
    today = [_entry("OpenAI 推出 GPT-Ada", 8)] + _filler(9)
    assert _pick_today(tmp_path, "zh-TW", today)[0]["title"] == "OpenAI 推出 GPT-Ada"


@pytest.mark.parametrize("lang", LANGS)
def test_new_version_is_not_mistaken_for_yesterdays_follow_up(tmp_path, lang):
    """昨天播過 Claude Opus 5.6，今天的 5.7 是新發表。"""
    _write_history(tmp_path, "2026-12-21", lang, ["Anthropic 推出 Claude Opus 5.6"])
    today = [_entry("Anthropic 推出 Claude Opus 5.7", 8)] + _filler(9)
    picked = _pick_today(tmp_path, lang, today)
    assert picked[0]["title"] == "Anthropic 推出 Claude Opus 5.7"
    assert not picked[0].get("_follow_up")


@pytest.mark.parametrize("lang", LANGS)
def test_replay_2026_12_22_real_data(tmp_path, lang):
    """事故當天的真實日報：三個旗艦發表四語都要有，仍是 9 則。"""
    issue = json.loads(FIXTURE.read_text(encoding="utf-8"))
    picked = select_podcast_entries(issue, lang=lang)
    assert len(picked) == 9
    assert sorted(_keys(picked[:3])) == ["claude 5.6", "gpt-6.2", "gpt-ada"]
    assert len(_keys(picked)) == 3


@pytest.mark.parametrize("lang", LANGS)
def test_episode_generation_uses_this_languages_history(tmp_path, lang):
    """整條產線（假語音）：四語都能出稿，且讀的是同語言的播出紀錄。"""
    _write_history(tmp_path, "2026-12-21", lang, ["OpenAI 推出 GPT-Ada"])
    issue = json.loads(FIXTURE.read_text(encoding="utf-8"))
    issue_path = tmp_path / "2026-12-22.json"
    issue_path.write_text(json.dumps(issue, ensure_ascii=False), encoding="utf-8")

    def fake_tts(text, out_mp3, *args):
        out_mp3.write_bytes(b"mp3")
        return "fake", 60.0

    generate_podcast_for_issue(
        issue_path, tmp_path / "podcast", lang=lang, backend="template", tts_fn=fake_tts
    )
    stem = podcast._podcast_stem("2026-12-22", lang)
    meta = json.loads((tmp_path / "podcast" / f"{stem}.json").read_text(encoding="utf-8"))
    by_url = {e["url"]: e["title"] for e in issue["entries"]}
    keys = _keys({"title": by_url[url]} for url in meta["picked_urls"][:2])
    assert sorted(keys) == ["claude 5.6", "gpt-6.2"]
