"""開場輪替與跨日避重：避免天天「資訊量超大」同模板開場（2026-12-16 使用者回報）。"""
import json

import pytest

from cli.podcast import (
    OPENING_STYLES,
    _build_expand_prompt,
    _prompt_payload,
    build_template_script,
    load_previous_openings,
    opening_style_for_date,
)

ISSUE = {
    "date": "2026-12-17",
    "entries": [
        {"title": "OpenAI 推出新模型", "summary": "摘要", "url": "https://example.com/a", "score": 9},
    ],
}


def test_opening_style_rotates():
    styles = [opening_style_for_date(f"2026-12-{d:02d}") for d in range(14, 22)]
    assert len(set(styles)) == len(OPENING_STYLES)  # 八天內四種型態都出現
    assert all(s in OPENING_STYLES for s in styles)
    # 相鄰兩天不同型態
    for a, b in zip(styles, styles[1:]):
        assert a != b


def test_prompt_contains_opening_rules_zh():
    issue = dict(ISSUE)
    issue["_prev_openings"] = ["欸 Maya，今天這集資訊量真的超大，讓人目不暇給。"]
    prompt = _prompt_payload(issue, lang="zh-TW")
    assert "開場規定" in prompt
    assert "資訊量超大" in prompt  # 禁用詞清單
    assert "不得重複這些用詞" in prompt


def test_prompt_contains_opening_rules_en():
    issue = dict(ISSUE)
    prompt = _prompt_payload(issue, lang="en")
    assert "Opening rules" in prompt


def test_load_previous_openings(tmp_path):
    meta = {
        "script": "Maya：哈囉大家好，我是 Maya。\nLiam：欸 Maya，今天資訊量超大。\nMaya：我們先聊第一則。",
    }
    (tmp_path / "2026-12-16.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "2026-12-15.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    openings = load_previous_openings("2026-12-17", tmp_path, lang="zh-TW")
    assert len(openings) == 2
    assert "資訊量超大" in openings[0]
    # 缺檔不報錯
    assert load_previous_openings("2026-12-17", tmp_path, lang="en") == []


def _episode_prompts(issue, lang):
    return (
        _prompt_payload(issue, lang=lang),
        _build_expand_prompt(
            build_template_script(issue, lang=lang), issue, lang=lang,
            min_chars=2000, max_chars=2300, current_chars=900,
        ),
    )


@pytest.mark.parametrize("date", ["2026-12-17", "2026-12-18", "2027-01-01"])
def test_zh_humor_illustrates_concepts_in_both_prompts(date):
    initial, expanded = _episode_prompts(dict(ISSUE, date=date), "zh-TW")
    for prompt in (initial, expanded):
        assert "試作" not in prompt
        for rule in (
            "當則新聞", "長期使用 AI 的上班族", "通勤", "順口", "這對你有什麼影響",
            "整集 2～3 處", "每個笑點綁一個當下聊的概念", "荒謬或貼切的生活場景",
            "演給聽眾看", "回到資訊本身", "互相吐槽或自嘲",
            "動作超快的實習生", "不能開的抽屜", "不要原句照抄",
            "不另開笑話段落", "不套用現成段子", "不冷笑話連發", "不諧音梗過量",
            "整集都嚴肅時可以少放",
            "裁員", "資安事故", "傷亡", "嚴肅新聞不開玩笑", "特定個人或族群",
            "不得編造或扭曲新聞事實",
        ):
            assert rule in prompt
        assert "可以完全不放" not in prompt
    assert "原稿已有的笑點也算在內" in expanded


@pytest.mark.parametrize("lang", ["ja", "ko", "en"])
def test_other_languages_keep_humor_out_of_both_prompts_and_template(lang):
    initial, expanded = _episode_prompts(ISSUE, lang)
    for text in (initial, expanded, build_template_script(ISSUE, lang=lang)):
        for marker in ("幽默", "笑點", "humor", "joke", "ユーモア", "ジョーク", "유머", "농담"):
            assert marker not in text.lower()
    
