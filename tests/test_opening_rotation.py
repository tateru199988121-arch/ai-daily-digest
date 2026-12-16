"""開場輪替與跨日避重：避免天天「資訊量超大」同模板開場（2026-12-16 使用者回報）。"""
import json

from cli.podcast import (
    OPENING_STYLES,
    _prompt_payload,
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


def test_humor_trial_zh_only_on_trial_date():
    # 試作日 2026-12-17 中文 prompt 含幽默規定
    prompt = _prompt_payload(dict(ISSUE), lang="zh-TW")
    assert "幽默規定（試作）" in prompt
    # 非試作日不啟用
    other = dict(ISSUE, date="2026-12-18")
    assert "幽默規定（試作）" not in _prompt_payload(other, lang="zh-TW")
    # 其他語言不啟用
    assert "Humor" not in _prompt_payload(dict(ISSUE), lang="en")
    
