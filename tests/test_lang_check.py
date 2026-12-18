import json
from datetime import datetime
from pathlib import Path

import pytest

from cli import podcast
from cli.health_check import run_health_check
from core.health import TAIPEI_TZ, check_title_language


FIXTURES = Path(__file__).parent / "fixtures" / "podcast_scripts"
ISSUE = {
    "date": "2026-12-18",
    "entries": [
        {
            "title": "Google正式發表全雙工語音模型",
            "summary": "使用者可以即時交談並在回應中途發問。",
            "category": "模型",
            "score": 10,
        },
    ],
}
KEYWORDS = ["Anthropic", "Google", "AI"]
FIRST_LEAK_START = "Google正式發表了首款具備同時看、聽、講能力的"
SECOND_LEAK = "各位聽眾大家好，歡迎收聽今天的AI前沿速遞。"


def _load_script(stem):
    return json.loads((FIXTURES / f"{stem}.json").read_text(encoding="utf-8"))["script"]


@pytest.mark.parametrize(
    ("stem", "expected_count"),
    [
        ("2026-12-18-ja", 2),
        ("2026-12-16-ko", 27),
        ("2026-12-16-ja", 0),
        ("2026-12-17-ja", 0),
        ("2026-12-18-ko", 0),
        ("2026-12-16-en", 0),
        ("2026-12-18-en", 0),
    ],
)
def test_foreign_sentences_from_actual_episodes(stem, expected_count):
    from core.lang_check import foreign_sentences

    found = foreign_sentences(_load_script(stem), stem.rsplit("-", 1)[1])
    assert len(found) == expected_count
    if stem == "2026-12-18-ja":
        assert found[0].startswith(FIRST_LEAK_START)
        assert found[1] == SECOND_LEAK


@pytest.mark.parametrize(
    ("script", "lang", "expected"),
    [
        ("Maya：本日発表された新モデルです。", "ja", []),
        ("Liam：OpenAI GPT-6.3 Astra。", "ja", []),
        ("Maya：大家好。", "ja", []),
        (
            "Maya：구글이 발표했습니다. 蘋果新版 Siri 正式登場.",
            "ko",
            ["蘋果新版 Siri 正式登場."],
        ),
        ("Maya：Hello 大家好.", "en", ["Hello 大家好."]),
        ("Maya：㐀ㄱぁ Hello。", "zh-TW", []),
        ("Maya：㐀ㄱぁ Hello。", "unknown", []),
        ("Maya：㐀㐁㐂㐃㐄㐅・ー。", "ja", ["㐀㐁㐂㐃㐄㐅・ー。"]),
        ("Maya：ㄱ 圖片分析。", "ko", []),
        ("Maya：㐀。", "en", ["㐀。"]),
    ],
)
def test_foreign_sentence_rules(script, lang, expected):
    from core.lang_check import foreign_sentences

    assert foreign_sentences(script, lang) == expected


def test_split_units_preserves_sentence_punctuation_and_decimal():
    from core.lang_check import split_units

    assert split_units("Maya:  GPT-6.3 is here.  Next!\n\nLiam： 本日です。 そうです？") == [
        "GPT-6.3 is here.",
        "Next!",
        "本日です。",
        "そうです？",
    ]


def test_strip_foreign_sentences_keeps_japanese_opening_and_length():
    from core.lang_check import foreign_sentences, strip_foreign_sentences

    original = _load_script("2026-12-18-ja")
    stripped = strip_foreign_sentences(original, "ja")
    assert foreign_sentences(stripped, "ja") == []
    assert stripped.lstrip().startswith("Maya：")
    assert len(stripped) >= 0.95 * len(original)


def test_strip_foreign_sentences_removes_empty_turns_and_keeps_speaker_prefix():
    from core.lang_check import strip_foreign_sentences

    script = "Maya: Hello there. 請聽這則新聞。  Next!\nLiam：這句是中文。\nLiam：Back to you."
    assert strip_foreign_sentences(script, "en") == "Maya: Hello there. Next!\nLiam：Back to you."
    assert strip_foreign_sentences(script, "zh-TW") == script


@pytest.mark.parametrize(
    ("lang", "ai_title", "expected"),
    [
        ("ja", "", "Anthropic・Google・AIの最新動向｜AIデイリー速報 12/18"),
        ("ko", "", "Anthropic・Google・AI 최신 동향｜AI 데일리 브리핑 12/18"),
        ("ja", "Anthropic・Google・AI", "Anthropic・Google・AIの最新動向｜AIデイリー速報 12/18"),
        ("ko", "Anthropic・Google・AI", "Anthropic・Google・AI 최신 동향｜AI 데일리 브리핑 12/18"),
        (
            "zh-TW",
            "Google全雙工Gemini Live Duplex 1亮相，GitHub Copilot與Anthropic生態系迎來語音與桌面自動化新功能",
            "Google全雙工Gemini Live Duplex 1亮相｜AI 每日日報 12/18",
        ),
        (
            "en",
            "Gemini Live Duplex and Mistral 5 Nano Release Highlights AI Updates for Developers",
            "Gemini Live Duplex and Mistral 5 Nano Release Highlights AI｜AI Daily Briefing 12/18",
        ),
    ],
)
def test_episode_title_prefix_and_truncation(lang, ai_title, expected):
    title = podcast.build_seo_episode_title(
        ISSUE["date"], ISSUE["entries"], lang=lang, keywords=KEYWORDS, ai_title=ai_title,
    )
    assert title == expected
    assert check_title_language(lang, title) is None


def test_long_chinese_title_ignores_whitespace_before_cut_range():
    ai_title = (
        "Google 發表全雙工即時語音模型並同步整合桌面自動化代理與開發者工具鏈"
        "讓使用者可以邊看邊聽邊講還能隨時打斷對話而且延遲大幅降低的新世代互動介面"
    )
    title = podcast.build_seo_episode_title(ISSUE["date"], [], lang="zh-TW", ai_title=ai_title)
    assert title.split("｜", 1)[0] == ai_title[:60]


def test_japanese_title_requires_kana_before_separator():
    title = "Anthropic・Google・AI｜AIデイリー速報 12/18"
    assert check_title_language("ja", title) == f"日文 Podcast 標題缺少日文假名（{title}）"


@pytest.mark.parametrize("backend", ["gemini", "agy"])
def test_dirty_draft_is_regenerated_with_strict_prompt(monkeypatch, backend):
    dirty = _load_script("2026-12-18-ja")
    clean = _load_script("2026-12-17-ja")
    generated = iter([dirty, clean])
    prompts = []

    def fake_generate(prompt, *, lang):
        prompts.append(prompt)
        return next(generated)

    monkeypatch.setattr(podcast, f"_script_via_{backend}", fake_generate)
    monkeypatch.setattr(podcast, "_expand_script_if_short", lambda script, *a, **kw: script)

    assert podcast.generate_script(ISSUE, backend=backend, lang="ja") == (clean, backend)
    assert len(prompts) == 2
    assert (
        "The input highlights are in Chinese; the hook fact and every line must be "
        "written in the target language. Never copy Chinese sentences."
    ) in prompts[0]
    assert "STRICT LANGUAGE RULE" in prompts[1]
    assert f"«{dirty.split('：', 1)[1][:40]}»" in prompts[1]


def test_persistently_dirty_draft_is_stripped_when_long_enough(monkeypatch):
    dirty = _load_script("2026-12-18-ja")
    monkeypatch.setattr(podcast, "_script_via_gemini", lambda *a, **kw: dirty)
    monkeypatch.setattr(podcast, "_expand_script_if_short", lambda script, *a, **kw: script)

    script, backend = podcast.generate_script(ISSUE, backend="gemini", lang="ja")
    assert backend == "gemini"
    assert SECOND_LEAK not in script

    from core.lang_check import foreign_sentences

    assert foreign_sentences(script, "ja") == []
    assert podcast._has_valid_dialogue_format(script, lang="ja")
    assert len(script) >= 0.85 * len(dirty)


@pytest.mark.parametrize("lang", ["ja", "ko", "en"])
@pytest.mark.parametrize("outcome", ["all_chinese", "exception", "template"])
def test_template_is_clean_with_chinese_highlights(monkeypatch, lang, outcome):
    calls = 0

    def fake_generate(*args, **kwargs):
        nonlocal calls
        calls += 1
        if outcome == "exception":
            raise RuntimeError("offline")
        return "Maya：今天的新聞有很多值得關注的地方。\nLiam：我們來深入討論這項模型的功能。"

    monkeypatch.setattr(podcast, "_script_via_gemini", fake_generate)
    monkeypatch.setattr(podcast, "_expand_script_if_short", lambda script, *a, **kw: script)

    backend = "template" if outcome == "template" else "gemini"
    script, used_backend = podcast.generate_script(ISSUE, backend=backend, lang=lang)
    assert used_backend == "template"
    assert calls == {"all_chinese": 2, "exception": 1, "template": 0}[outcome]
    assert podcast._has_valid_dialogue_format(script, lang=lang)

    from core.lang_check import foreign_sentences

    assert foreign_sentences(script, lang) == []
    assert ISSUE["entries"][0]["summary"] not in script


def test_chinese_generation_keeps_original_draft(monkeypatch):
    original = _load_script("2026-12-18-ja")
    calls = []

    def fake_generate(prompt, *, lang):
        calls.append(prompt)
        return original

    monkeypatch.setattr(podcast, "_script_via_gemini", fake_generate)
    monkeypatch.setattr(podcast, "_expand_script_if_short", lambda script, *a, **kw: script)

    assert podcast.generate_script(ISSUE, backend="gemini", lang="zh-TW") == (original, "gemini")
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("stem", "checked", "report_has_leak"),
    [
        ("2026-12-18-ja", True, True),
        ("2026-12-17-ja", True, False),
        (None, True, False),
        ("invalid_json", True, False),
        ("2026-12-18-ja", False, False),
    ],
)
def test_daily_check_reads_local_script_and_marks_runs(
    tmp_path, monkeypatch, stem, checked, report_has_leak,
):
    today = "2026-12-18"
    github_output = tmp_path / "step-output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(github_output))
    if stem:
        podcast_dir = tmp_path / "podcast"
        podcast_dir.mkdir()
        contents = "{" if stem == "invalid_json" else json.dumps({"script": _load_script(stem)})
        (podcast_dir / f"{today}-ja.json").write_text(contents, encoding="utf-8")

    def fake_fetch(url, method):
        return 200, {}, "<rss><channel></channel></rss>"

    exit_code, summary, _ = run_health_check(
        now=datetime(2026, 12, 18, 8 if checked else 7, tzinfo=TAIPEI_TZ),
        event_name="schedule",
        output_dir=tmp_path,
        fetcher=fake_fetch,
    )
    assert ("日文 Podcast 腳本混入非日文句子 2 句" in summary) == report_has_leak
    if checked:
        assert exit_code == 1  # 缺少 feed 集數，仍須記錄已執行檢查。
        assert github_output.read_text(encoding="utf-8").splitlines() == ["checked=true"]
    else:
        assert exit_code == 0
        assert not github_output.exists()
