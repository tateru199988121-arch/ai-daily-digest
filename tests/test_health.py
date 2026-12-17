"""每日節目健康檢查測試（core/health.py、cli/health_check.py、auto-update.yml 結構檢查）。"""

import ast
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from cli.health_check import fetch_with_retry, run_health_check
from core.health import (
    EpisodeInfo,
    HeadResult,
    check_daily_json,
    check_html_scores,
    check_podcast_episode,
    check_update_job,
    format_report,
    parse_latest_episode,
    should_check,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TAIPEI_TZ = timezone(timedelta(hours=8))


def _make_feed_xml(title: str, audio_url: str, length: int, duration: int) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd">\n'
        "  <channel>\n"
        "    <title>AI Daily</title>\n"
        "    <item>\n"
        f"      <title>{title}</title>\n"
        f'      <enclosure url="{audio_url}" length="{length}" type="audio/mpeg" />\n'
        f"      <itunes:duration>{duration}</itunes:duration>\n"
        "    </item>\n"
        "  </channel>\n"
        "</rss>\n"
    )


def test_real_bad_data_2026_12_17_ja_and_ko():
    """必測：2026-12-17 的真實壞資料。
    期望值（主管手算）：
    - 日文長 117 秒、標題「Gemini Live 1 and Ge・Further theorems bey・obra/superpowers｜AIデイリー速報 12/17」
      （中點「・」不算假名）→ 恰好 2 個問題（太短、標題不是日文）。
    - 韓文長 118 秒、標題「Gemini Live 1 and Ge・Further theorems bey・obra/superpowers｜AI 데일리 브리핑 12/17」
      → 恰好 2 個問題（太短、標題不是韓文）。
    """
    ja_ep = EpisodeInfo(
        title="Gemini Live 1 and Ge・Further theorems bey・obra/superpowers｜AIデイリー速報 12/17",
        audio_url="https://aidailycast.com/audio/2026-12-17-ja.mp3",
        duration_sec=117,
        enclosure_length=2_500_000,
    )
    ja_head = HeadResult(status=200, content_length=2_500_000)
    ja_issues = check_podcast_episode("ja", ja_ep, "2026-12-17", ja_head)
    assert len(ja_issues) == 2

    ko_ep = EpisodeInfo(
        title="Gemini Live 1 and Ge・Further theorems bey・obra/superpowers｜AI 데일리 브리핑 12/17",
        audio_url="https://aidailycast.com/audio/2026-12-17-ko.mp3",
        duration_sec=118,
        enclosure_length=2_500_000,
    )
    ko_head = HeadResult(status=200, content_length=2_500_000)
    ko_issues = check_podcast_episode("ko", ko_ep, "2026-12-17", ko_head)
    assert len(ko_issues) == 2


def test_real_fixed_data_all_four_languages_zero_issues():
    """必測：修好後的真實資料。
    期望值（主管手算）：
    - 日文 527 秒「VRAMShareと最新AIモデル動向：エージェント安全規制の最前線｜AIデイリー速報 12/17」→ 0 個問題
    - 韓文 523 秒「구글 AI 10억 달러 화해와 딥시크 플래시 코딩 성능 역전｜AI 데일리 브리핑 12/17」→ 0 個問題
    - 中文 545 秒 → 0 個問題
    - 英文 481 秒 → 0 個問題
    """
    cases = [
        (
            "zh-TW",
            "DeepSeek Flash 編碼基準超越對手與 Google AI 新進展｜AI 每日日報 12/17",
            "https://aidailycast.com/audio/2026-12-17.mp3",
            545,
        ),
        (
            "ja",
            "VRAMShareと最新AIモデル動向：エージェント安全規制の最前線｜AIデイリー速報 12/17",
            "https://aidailycast.com/audio/2026-12-17-ja.mp3",
            527,
        ),
        (
            "ko",
            "구글 AI 10억 달러 화해와 딥시크 플래시 코딩 성능 역전｜AI 데일리 브리핑 12/17",
            "https://aidailycast.com/audio/2026-12-17-ko.mp3",
            523,
        ),
        (
            "en",
            "DeepSeek Flash Coding Surge and Google AI Updates｜AI Daily Cast 12/17",
            "https://aidailycast.com/audio/2026-12-17-en.mp3",
            481,
        ),
    ]
    for lang, title, url, duration in cases:
        ep = EpisodeInfo(title=title, audio_url=url, duration_sec=duration, enclosure_length=5_000_000)
        head = HeadResult(status=200, content_length=5_000_000)
        assert check_podcast_episode(lang, ep, "2026-12-17", head) == []


def test_duration_boundary_and_stale_episode_stops_further_checks():
    """必測：長度邊界與過期集數。
    期望值（主管手算）：
    - 299 秒 → 有 1 個問題；300 秒 → 0 個問題。
    - 最新一集是昨天（2026-12-16），即使長度 100 秒、標題錯誤 → 只報 1 個問題，不再重複報長度、標題。
    """
    head = HeadResult(status=200, content_length=2_000_000)
    ep_299 = EpisodeInfo(
        title="中文標題測試｜AI 每日日報 12/17",
        audio_url="https://aidailycast.com/audio/2026-12-17.mp3",
        duration_sec=299,
        enclosure_length=2_000_000,
    )
    assert len(check_podcast_episode("zh-TW", ep_299, "2026-12-17", head)) == 1

    ep_300 = EpisodeInfo(
        title="中文標題測試｜AI 每日日報 12/17",
        audio_url="https://aidailycast.com/audio/2026-12-17.mp3",
        duration_sec=300,
        enclosure_length=2_000_000,
    )
    assert check_podcast_episode("zh-TW", ep_300, "2026-12-17", head) == []

    stale_ep = EpisodeInfo(
        title="English only title｜AI 每日日報 12/16",
        audio_url="https://aidailycast.com/audio/2026-12-16.mp3",
        duration_sec=100,
        enclosure_length=500,
    )
    stale_issues = check_podcast_episode("zh-TW", stale_ep, "2026-12-17", head)
    assert len(stale_issues) == 1


def test_audio_head_size_mismatch_and_too_small():
    """音檔 HEAD 檢查：非 200、大小不等於 feed length、或小於 1,000,000 bytes 都要報問題。"""
    ep = EpisodeInfo(
        title="中文標題測試｜AI 每日日報 12/17",
        audio_url="https://aidailycast.com/audio/2026-12-17.mp3",
        duration_sec=400,
        enclosure_length=1_500_000,
    )
    assert len(check_podcast_episode("zh-TW", ep, "2026-12-17", HeadResult(status=404, content_length=None))) == 1
    assert len(check_podcast_episode("zh-TW", ep, "2026-12-17", HeadResult(status=200, content_length=1_400_000))) == 1

    small_ep = EpisodeInfo(
        title="中文標題測試｜AI 每日日報 12/17",
        audio_url="https://aidailycast.com/audio/2026-12-17.mp3",
        duration_sec=400,
        enclosure_length=999_999,
    )
    assert len(check_podcast_episode("zh-TW", small_ep, "2026-12-17", HeadResult(status=200, content_length=999_999))) == 1


def test_english_title_rejects_cjk_kana_hangul_and_ja_rejects_prolonged_mark():
    """語言字元邊界：英文不得有漢字、假名、韓文；日文長音「ー」和中點「・」不算假名。"""
    head = HeadResult(status=200, content_length=2_000_000)
    for bad_en in ["AI 新模型｜AI Daily Cast 12/17", "AI テスト｜AI Daily Cast 12/17", "AI 뉴스｜AI Daily Cast 12/17"]:
        ep = EpisodeInfo(
            title=bad_en,
            audio_url="https://aidailycast.com/audio/2026-12-17-en.mp3",
            duration_sec=400,
            enclosure_length=2_000_000,
        )
        assert len(check_podcast_episode("en", ep, "2026-12-17", head)) == 1

    ja_only_prolonged = EpisodeInfo(
        title="OpenAIーDeepMind・News｜AIデイリー速報 12/17",
        audio_url="https://aidailycast.com/audio/2026-12-17-ja.mp3",
        duration_sec=400,
        enclosure_length=2_000_000,
    )
    assert len(check_podcast_episode("ja", ja_only_prolonged, "2026-12-17", head)) == 1


def test_daily_json_chinese_ratio_and_fake_summarizer():
    """必測：日報中文比例與 summarizer。
    期望值（主管手算）：
    - 166 則有 77 則中文（46%）→ 有問題
    - 127 則全中文 → 沒問題
    - 10 則 9 則中文（剛好 90%）→ 沒問題
    - summarizer 為 "fake" → 有問題
    """
    entries_166 = [{"title": f"中文標題 {i}"} for i in range(77)] + [
        {"title": f"English Title {i}"} for i in range(166 - 77)
    ]
    issues_166 = check_daily_json({"summarizer": "gemini", "entries": entries_166}, "2026-12-17")
    assert len(issues_166) == 1
    assert "46%" in issues_166[0]

    entries_127 = [{"title": f"中文標題 {i}"} for i in range(127)]
    assert check_daily_json({"summarizer": "gemini", "entries": entries_127}, "2026-12-17") == []

    entries_10 = [{"title": f"中文標題 {i}"} for i in range(9)] + [{"title": "English Title"}]
    assert check_daily_json({"summarizer": "gemini", "entries": entries_10}, "2026-12-17") == []

    issues_fake = check_daily_json({"summarizer": "fake", "entries": entries_10}, "2026-12-17")
    assert len(issues_fake) == 1


def test_html_score_check():
    """必測：頁面分數檢查（只看 data-score、含 score 的 class 元素、以及「重要度 N/10」）。"""
    # 首頁大字跨標籤
    radar_html = '<div class="radar-score"><strong>336427</strong><span>/10</span></div>'
    issues = check_html_scores(radar_html, "首頁")
    assert len(issues) == 1
    assert "336427" in issues[0]

    # 各類真實分數異常 → 各 1 個問題
    for snippet, expected_num in [
        ('<span class="score-pill">336427/10</span>', "336427"),
        ('<span class="score-pill">重要度 11/10</span>', "11"),
        ('<span class="ticker-score">2571/10</span>', "2571"),
        ('<li data-score="497426">', "497426"),
    ]:
        res = check_html_scores(snippet, "首頁")
        assert len(res) == 1, f"預期 1 個問題：{snippet} -> {res}"
        assert expected_num in res[0]

    # 日期與一般內文裡的 N/10 → 0 個問題
    for non_score in [
        "<h3>今日節目｜AI 每日日報 12/10</h3>",
        "<p>12/10 發表，測試得 45/10</p>",
    ]:
        assert check_html_scores(non_score, "首頁") == [], f"不應誤報：{non_score}"

    # 正常分數（<= 10）→ 0 個問題
    for ok_score in [
        "重要度 10/10",
        '<div class="radar-score"><strong>9</strong><span>/10</span></div>',
        '<li data-score="0">',
    ]:
        assert check_html_scores(ok_score, "首頁") == [], f"不應誤報：{ok_score}"


def test_should_check_schedule_and_dispatch():
    """必測：should_check 台灣時間與事件判斷。
    期望值（主管手算）：
    - 07:59 dispatch → False
    - 08:00 dispatch → True
    - 08:59 dispatch → True
    - 09:00 dispatch → False
    - 09:00 schedule → True
    - 07:30 schedule → False
    - UTC 00:00（台灣 08:00）→ True
    """
    assert should_check(datetime(2026, 12, 17, 7, 59, tzinfo=TAIPEI_TZ), "workflow_dispatch") is False
    assert should_check(datetime(2026, 12, 17, 8, 0, tzinfo=TAIPEI_TZ), "workflow_dispatch") is True
    assert should_check(datetime(2026, 12, 17, 8, 59, tzinfo=TAIPEI_TZ), "workflow_dispatch") is True
    assert should_check(datetime(2026, 12, 17, 9, 0, tzinfo=TAIPEI_TZ), "workflow_dispatch") is False
    assert should_check(datetime(2026, 12, 17, 9, 0, tzinfo=TAIPEI_TZ), "schedule") is True
    assert should_check(datetime(2026, 12, 17, 7, 30, tzinfo=TAIPEI_TZ), "schedule") is False
    assert should_check(datetime(2026, 12, 17, 0, 0, tzinfo=timezone.utc), "workflow_dispatch") is True


def test_update_job_failure_and_fallback_issues():
    """規格二 #7：更新 job 失敗與 fallback 回退版本問題訊息。"""
    assert check_update_job("success", "current", "") == []
    assert check_update_job("failure", "current", "") == ["今天的更新流程失敗"]
    assert check_update_job("success", "fallback", "abc1234") == [
        "新程式沒通過測試，目前用前一個正常版本（abc1234）製作"
    ]


def test_feed_unreachable_retries_three_times_and_checks_other_languages(tmp_path):
    """必測：一個 feed 連不上：重試 3 次、等待 [20, 20]，列為問題，其他三種語言照樣檢查。
    期望值（主管手算）：
    - podcast-ja.xml 呼叫 3 次，sleep 記錄 [20, 20]
    - 其餘三種語言（zh-TW、ko、en）仍完整檢查且正常
    - 總問題數為 1，結束碼為 1
    """
    daily_file = tmp_path / "2026-12-17.json"
    daily_file.write_text(
        json.dumps(
            {"summarizer": "gemini", "entries": [{"title": f"中文新聞 {i}"} for i in range(10)]},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    feeds = {
        "https://aidailycast.com/podcast.xml": _make_feed_xml(
            "中文節目｜AI 每日日報 12/17",
            "https://aidailycast.com/audio/2026-12-17.mp3",
            5_000_000,
            545,
        ),
        "https://aidailycast.com/podcast-ko.xml": _make_feed_xml(
            "구글 AI 뉴스｜AI 데일리 브리핑 12/17",
            "https://aidailycast.com/audio/2026-12-17-ko.mp3",
            5_000_000,
            523,
        ),
        "https://aidailycast.com/podcast-en.xml": _make_feed_xml(
            "Google AI News｜AI Daily Cast 12/17",
            "https://aidailycast.com/audio/2026-12-17-en.mp3",
            5_000_000,
            481,
        ),
    }

    calls: list[tuple[str, str]] = []
    sleeps: list[float] = []

    def fake_fetcher(url: str, method: str):
        calls.append((method, url))
        if url == "https://aidailycast.com/podcast-ja.xml":
            raise OSError("connection refused")
        if method == "HEAD" and url.endswith(".mp3"):
            return 200, {"content-length": "5000000"}, ""
        if url in feeds:
            return 200, {}, feeds[url]
        if url in ("https://aidailycast.com/", "https://aidailycast.com/daily/2026-12-17.html"):
            return 200, {}, "<html><body>10/10</body></html>"
        return 404, {}, ""

    exit_code, summary, annotations = run_health_check(
        now=datetime(2026, 12, 17, 8, 15, tzinfo=TAIPEI_TZ),
        event_name="workflow_dispatch",
        output_dir=tmp_path,
        base_url="https://aidailycast.com",
        update_result="success",
        code_status="current",
        fetcher=fake_fetcher,
        sleep_fn=sleeps.append,
    )

    ja_calls = [c for c in calls if c[1] == "https://aidailycast.com/podcast-ja.xml"]
    assert len(ja_calls) == 3
    assert sleeps == [20, 20]
    assert ("GET", "https://aidailycast.com/podcast.xml") in calls
    assert ("GET", "https://aidailycast.com/podcast-ko.xml") in calls
    assert ("GET", "https://aidailycast.com/podcast-en.xml") in calls
    assert exit_code == 1
    assert summary.startswith("今天（12/17）的節目有 1 個問題")
    assert len(annotations) == 1
    assert annotations[0].startswith("::error title=每日節目檢查::")


def test_format_report_ok():
    """沒問題時輸出「今天（12/17）四種語言和日報都正常」與各語言長度。"""
    summary, annotations = format_report(
        date(2026, 12, 17),
        [],
        {"zh-TW": 545, "ja": 527, "ko": 523, "en": 481},
    )
    assert "今天（12/17）四種語言和日報都正常" in summary
    assert "545" in summary and "527" in summary and "523" in summary and "481" in summary
    assert annotations == []


def test_health_modules_only_import_stdlib():
    """必測：core/health.py、cli/health_check.py 的 import 全是標準庫（health_check 可 import core.health）。
    期望值（主管手算）：
    - core/health.py 所有頂層 import 都在 sys.stdlib_module_names
    - cli/health_check.py 所有頂層 import 都在 sys.stdlib_module_names 或 core.health
    """
    stdlib = sys.stdlib_module_names

    def _top_imports(py_path: Path) -> set[str]:
        tree = ast.parse(py_path.read_text(encoding="utf-8"))
        found: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    found.add(alias.name)
            elif isinstance(node, ast.ImportFrom) and node.module:
                found.add(node.module)
        return found

    core_imports = _top_imports(PROJECT_ROOT / "core" / "health.py")
    for mod in core_imports:
        assert mod.split(".")[0] in stdlib, f"core/health.py 不得 import 非標準庫模組: {mod}"

    cli_imports = _top_imports(PROJECT_ROOT / "cli" / "health_check.py")
    for mod in cli_imports:
        if mod == "core.health" or mod == "core":
            continue
        assert mod.split(".")[0] in stdlib, f"cli/health_check.py 不得 import 非標準庫模組: {mod}"


def test_auto_update_workflow_structure():
    """必測：auto-update.yml 兩個 job 的 checkout 都有 ref: main；permissions 沒有比現在多；
    更新 job 的測試步驟改成呼叫 use_good_code.sh。
    """
    wf_path = PROJECT_ROOT / ".github" / "workflows" / "auto-update.yml"
    text = wf_path.read_text(encoding="utf-8")

    assert re.search(r"^name:\s*Podcast 自動更新與每日檢查\s*$", text, re.MULTILINE)
    assert "update-and-publish:" in text
    assert "daily-check:" in text

    # 切出兩個 job 區塊
    update_match = re.search(
        r"^  update-and-publish:\n(.*?)(?=^  daily-check:)", text, re.MULTILINE | re.DOTALL
    )
    daily_match = re.search(r"^  daily-check:\n(.*)", text, re.MULTILINE | re.DOTALL)
    assert update_match is not None, "找不到 update-and-publish job"
    assert daily_match is not None, "找不到 daily-check job"
    update_block = update_match.group(1)
    daily_block = daily_match.group(1)

    # 兩個 job 的 checkout 都有 ref: main
    for label, block in (("update-and-publish", update_block), ("daily-check", daily_block)):
        assert "actions/checkout@" in block, f"{label} 缺少 checkout 步驟"
        assert re.search(r"^\s+ref:\s*main\s*$", block, re.MULTILINE), f"{label} checkout 缺少 ref: main"

    # permissions 沒有比現在（contents: write）多，且 daily-check 只有 contents: read
    perm_blocks = re.findall(r"permissions:\s*\n((?:\s+[a-zA-Z0-9_-]+:\s*\S+\s*\n?)+)", text)
    for pb in perm_blocks:
        for line in pb.strip().splitlines():
            key, val = [x.strip() for x in line.split(":", 1)]
            assert key == "contents", f"permissions 不可擴大：{key}: {val}"
            assert val in ("read", "write"), f"permissions 值不合法：{val}"

    assert re.search(r"permissions:\s*\n\s+contents:\s*read\b", daily_block), "daily-check permissions 應為 contents: read"

    # 更新 job 的測試步驟改成呼叫 use_good_code.sh，且有 code 與 good_commit outputs
    assert "use_good_code.sh" in update_block, "update-and-publish 缺少呼叫 use_good_code.sh 的步驟"
    assert re.search(r"^\s+outputs:\s*$", update_block, re.MULTILINE)
    assert re.search(r"^\s+code:\s*", update_block, re.MULTILINE)
    assert re.search(r"^\s+good_commit:\s*", update_block, re.MULTILINE)
