"""備援標題語言檢查：中文來源標題不得漏進英/日/韓集數標題（2026-12-16 事故）。"""
from cli.podcast import _phrase_fits_lang, build_seo_episode_title

PICKED_ZH = [
    {"title": "【10 種用法一次看】Apple Siri AI 繁中版登場！能一次處理千封郵件、整理桌面"},
    {"title": "Google 重新打造 Gemini 個人 AI 代理人，迎戰 Meta Muse 及 OpenAI"},
    {"title": "OpenAI 推出 Skydive，讓 AI 即時操控電腦"},
]
KEYWORDS = ["Apple Siri", "Gemini", "OpenAI Skydive"]


def _has_cjk(s: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in s)


def test_phrase_fits_lang():
    assert _phrase_fits_lang("Apple Siri AI 繁中版登場", "en") is False
    assert _phrase_fits_lang("Apple Siri AI", "en") is True
    assert _phrase_fits_lang("Google 重新打造 Gemini", "ko") is False
    assert _phrase_fits_lang("Gemini 에이전트", "ko") is True
    assert _phrase_fits_lang("GPT-6.3 Astra", "ko") is True
    assert _phrase_fits_lang("Apple Siri繁中版登場", "ja") is False
    assert _phrase_fits_lang("Apple Siri AIとGemini", "ja") is True
    assert _phrase_fits_lang("Apple Siri繁中版", "zh-TW") is True


def test_en_fallback_no_chinese():
    title = build_seo_episode_title("2026-12-16", PICKED_ZH, lang="en", keywords=KEYWORDS, ai_title="")
    assert not _has_cjk(title), title
    assert "AI Daily Briefing 12/16" in title


def test_ko_fallback_no_chinese_only_phrases():
    title = build_seo_episode_title("2026-12-16", PICKED_ZH, lang="ko", keywords=KEYWORDS, ai_title="")
    # 品牌含韓文；標題主體不得是中文片語拼湊
    assert "10 種用法" not in title and "重新打造" not in title, title
    assert "AI 데일리 브리핑 12/16" in title


def test_ja_fallback_no_chinese_only_phrases():
    title = build_seo_episode_title("2026-12-16", PICKED_ZH, lang="ja", keywords=KEYWORDS, ai_title="")
    assert "10 種用法" not in title and "繁中版登場" not in title, title


def test_wrong_lang_ai_title_rejected():
    title = build_seo_episode_title(
        "2026-12-16", PICKED_ZH, lang="en", keywords=KEYWORDS,
        ai_title="Apple Siri繁中版登場與AI代理人大戰",
    )
    assert not _has_cjk(title), title


def test_zh_unchanged():
    title = build_seo_episode_title("2026-12-16", PICKED_ZH, lang="zh-TW", keywords=KEYWORDS, ai_title="")
    assert _has_cjk(title)


def test_good_ai_title_kept():
    title = build_seo_episode_title(
        "2026-12-16", PICKED_ZH, lang="en", keywords=KEYWORDS,
        ai_title="Apple Siri Goes Traditional Chinese, OpenAI Skydive Debuts",
    )
    assert title.startswith("Apple Siri Goes Traditional Chinese")
    
