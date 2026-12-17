"""每日節目與日報健康檢查純邏輯模組（僅使用標準庫，無外部 I/O）。"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import html
import re
from typing import Any
from urllib.parse import urlparse
import xml.etree.ElementTree as ET

TAIPEI_TZ = timezone(timedelta(hours=8))
MIN_DURATION_SEC = 300
MIN_AUDIO_BYTES = 1_000_000
ITUNES_NS = "http://www.itunes.com/dtds/podcast-1.0.dtd"


@dataclass(frozen=True)
class PodcastFeedSpec:
    lang: str
    label: str
    feed_path: str
    audio_suffix: str


PODCAST_FEEDS: tuple[PodcastFeedSpec, ...] = (
    PodcastFeedSpec(lang="zh-TW", label="中文", feed_path="podcast.xml", audio_suffix=""),
    PodcastFeedSpec(lang="ja", label="日文", feed_path="podcast-ja.xml", audio_suffix="-ja"),
    PodcastFeedSpec(lang="ko", label="韓文", feed_path="podcast-ko.xml", audio_suffix="-ko"),
    PodcastFeedSpec(lang="en", label="英文", feed_path="podcast-en.xml", audio_suffix="-en"),
)

PODCAST_SPECS_BY_LANG: dict[str, PodcastFeedSpec] = {
    spec.lang: spec for spec in PODCAST_FEEDS
}


@dataclass(frozen=True)
class EpisodeInfo:
    title: str
    audio_url: str
    duration_sec: int
    enclosure_length: int


@dataclass(frozen=True)
class HeadResult:
    status: int | None
    content_length: int | None
    error: str | None = None


_HAN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
# 只算 U+3041–U+3096（平假名）與 U+30A1–U+30FA（片假名），中點「・」和長音「ー」不算
_KANA_RE = re.compile(r"[\u3041-\u3096\u30a1-\u30fa]")
_HANGUL_RE = re.compile(r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7a3]")
_SCRIPT_STYLE_RE = re.compile(
    r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_DATA_SCORE_RE = re.compile(
    r"""\bdata-score\s*=\s*["']\s*(\d+)\s*["']""", re.IGNORECASE
)
_SCORE_CLASS_ELEM_RE = re.compile(
    r"""<([a-zA-Z][a-zA-Z0-9]*)\b[^>]*\bclass\s*=\s*["'][^"']*score[^"']*["'][^>]*>(.*?)</\1>""",
    re.IGNORECASE | re.DOTALL,
)
_SCORE_CONTENT_RE = re.compile(r"(?:重要度\s*)?(\d+)\s*/\s*10")
_IMPORTANCE_SCORE_RE = re.compile(
    r"重要度(?:\s|<[^>]+>)*(\d+)(?:\s|<[^>]+>)*/(?:\s|<[^>]+>)*10(?!\d)"
)


def should_check(now: datetime, event_name: str) -> bool:
    """判斷是否應該執行每日 8 點檢查。

    規則：
    - 台灣時間 08:00–08:59 的每次執行都檢查。
    - 若 event_name == "schedule" 且台灣時間已過 08:00（>= 08:00）也檢查。
    - 其餘時間回傳 False。
    """
    tw_now = now.astimezone(TAIPEI_TZ) if now.tzinfo is not None else now.replace(tzinfo=TAIPEI_TZ)
    if tw_now.hour == 8:
        return True
    if event_name == "schedule" and tw_now.hour >= 8:
        return True
    return False


def _parse_duration_seconds(raw: str | None) -> int:
    text = (raw or "").strip()
    if not text:
        return 0
    if text.isdigit():
        return int(text)
    parts = text.split(":")
    if all(p.isdigit() for p in parts):
        nums = [int(p) for p in parts]
        if len(nums) == 2:
            return nums[0] * 60 + nums[1]
        if len(nums) == 3:
            return nums[0] * 3600 + nums[1] * 60 + nums[2]
    return 0


def parse_latest_episode(feed_xml: str) -> EpisodeInfo | None:
    """從 Podcast RSS XML 擷取最新一集資訊。"""
    root = ET.fromstring(feed_xml)
    item = root.find(".//channel/item")
    if item is None:
        item = root.find(".//item")
    if item is None:
        return None

    title = (item.findtext("title") or "").strip()
    enclosure = item.find("enclosure")
    audio_url = ""
    enclosure_length = 0
    if enclosure is not None:
        audio_url = (enclosure.attrib.get("url") or "").strip()
        raw_len = (enclosure.attrib.get("length") or "").strip()
        if raw_len.isdigit():
            enclosure_length = int(raw_len)

    raw_duration = item.findtext(f"{{{ITUNES_NS}}}duration")
    if raw_duration is None:
        for child in item:
            if child.tag.endswith("duration"):
                raw_duration = child.text
                break
    duration_sec = _parse_duration_seconds(raw_duration)
    return EpisodeInfo(
        title=title,
        audio_url=audio_url,
        duration_sec=duration_sec,
        enclosure_length=enclosure_length,
    )


def has_han(text: str) -> bool:
    return bool(_HAN_RE.search(text))


def has_kana(text: str) -> bool:
    return bool(_KANA_RE.search(text))


def has_hangul(text: str) -> bool:
    return bool(_HANGUL_RE.search(text))


def check_title_language(lang: str, title: str) -> str | None:
    """檢查標題在「｜」以前的部分是否符合目標語言字元規範。"""
    spec = PODCAST_SPECS_BY_LANG.get(lang)
    label = spec.label if spec else lang
    prefix = title.split("｜", 1)[0]

    if lang == "zh-TW":
        if not has_han(prefix):
            return f"{label} Podcast 標題缺少漢字（{title}）"
    elif lang == "ja":
        if not has_kana(prefix):
            return f"{label} Podcast 標題缺少日文假名（{title}）"
    elif lang == "ko":
        if not has_hangul(prefix):
            return f"{label} Podcast 標題缺少韓文字母（{title}）"
    elif lang == "en":
        if has_han(prefix) or has_kana(prefix) or has_hangul(prefix):
            return f"{label} Podcast 標題含有非英文（漢字／假名／韓文）字元（{title}）"
    return None


def check_podcast_episode(
    lang: str,
    episode: EpisodeInfo | None,
    today_str: str,
    head_result: HeadResult | None = None,
) -> list[str]:
    """檢查單一語言的 Podcast 最新一集。

    若最新一集不是今天（音檔網址不符 `/audio/YYYY-MM-DD[suffix].mp3`），
    僅回報 1 個問題，不再重複檢查長度、HEAD 與標題。
    """
    spec = PODCAST_SPECS_BY_LANG[lang]
    label = spec.label

    if episode is None:
        return [f"{label} Podcast feed 沒有任何集數"]

    expected_path = f"/audio/{today_str}{spec.audio_suffix}.mp3"
    actual_path = urlparse(episode.audio_url).path
    if actual_path != expected_path:
        return [f"{label} Podcast 最新一集不是今天（預期 {expected_path}，實際 {episode.audio_url or '無'}）"]

    issues: list[str] = []

    if episode.duration_sec < MIN_DURATION_SEC:
        issues.append(
            f"{label} Podcast 長度過短（{episode.duration_sec} 秒，低於 {MIN_DURATION_SEC} 秒）"
        )

    if head_result is not None:
        if head_result.error:
            issues.append(f"{label} Podcast 音檔 HEAD 請求失敗（{head_result.error}）")
        elif head_result.status != 200:
            issues.append(f"{label} Podcast 音檔 HEAD 回傳狀態碼 {head_result.status}")
        else:
            if head_result.content_length != episode.enclosure_length:
                issues.append(
                    f"{label} Podcast 音檔大小與 feed 不符（HEAD={head_result.content_length}，feed={episode.enclosure_length}）"
                )
            elif (
                head_result.content_length is None
                or head_result.content_length < MIN_AUDIO_BYTES
            ):
                issues.append(
                    f"{label} Podcast 音檔過小（{head_result.content_length} 位元組，低於 {MIN_AUDIO_BYTES} 位元組）"
                )

    title_issue = check_title_language(lang, episode.title)
    if title_issue:
        issues.append(title_issue)

    return issues


def check_daily_json(data: dict[str, Any] | None, today_str: str) -> list[str]:
    """檢查 output/YYYY-MM-DD.json 是否存在、summarizer 非 fake、且至少 90% 標題有漢字。"""
    if not isinstance(data, dict):
        return [f"今日日報 output/{today_str}.json 不存在或格式錯誤"]

    issues: list[str] = []
    summarizer = str(data.get("summarizer") or "").strip().lower()
    if summarizer == "fake":
        issues.append("今日日報使用 fake 摘要器，並非正常產出")

    entries = data.get("entries")
    if not isinstance(entries, list) or len(entries) == 0:
        issues.append("今日日報沒有任何條目")
    else:
        total = len(entries)
        zh_count = sum(
            1
            for entry in entries
            if isinstance(entry, dict) and has_han(str(entry.get("title") or ""))
        )
        if zh_count * 10 < total * 9:
            pct = int(zh_count * 100 / total)
            issues.append(
                f"今日日報中文標題比例過低（{zh_count}/{total}，僅 {pct}%，低於 90%）"
            )

    return issues


def check_html_scores(html_text: str, page_label: str) -> list[str]:
    """在原始 HTML 上檢查真正的評分（data-score、含 score 的 class 元素、重要度 N/10）是否超過 10。"""
    cleaned = _SCRIPT_STYLE_RE.sub(" ", html_text)

    bad_scores: list[str] = []

    def _record(num: int) -> None:
        if num > 10:
            token = f"{num}/10"
            if token not in bad_scores:
                bad_scores.append(token)

    for match in _DATA_SCORE_RE.finditer(cleaned):
        _record(int(match.group(1)))

    for match in _SCORE_CLASS_ELEM_RE.finditer(cleaned):
        inner_text = html.unescape(_HTML_TAG_RE.sub("", match.group(2))).strip()
        content_match = _SCORE_CONTENT_RE.fullmatch(inner_text)
        if content_match:
            _record(int(content_match.group(1)))

    for match in _IMPORTANCE_SCORE_RE.finditer(cleaned):
        _record(int(match.group(1)))

    if bad_scores:
        return [f"{page_label}出現異常評分（{'、'.join(bad_scores)}）"]
    return []


def check_update_job(
    update_result: str | None,
    code_status: str | None,
    good_commit: str | None,
) -> list[str]:
    """檢查更新 job 結果與程式回退狀態。"""
    issues: list[str] = []
    if update_result and update_result != "success":
        issues.append("今天的更新流程失敗")
    if code_status == "fallback":
        commit_text = (good_commit or "unknown").strip()
        issues.append(f"新程式沒通過測試，目前用前一個正常版本（{commit_text}）製作")
    return issues


def format_report(
    today_date: date,
    issues: list[str],
    durations: dict[str, int],
) -> tuple[str, list[str]]:
    """產生繁體中文報告與 GitHub Actions ::error:: 標註。"""
    md = f"{today_date.month}/{today_date.day}"
    if issues:
        lines = [f"今天（{md}）的節目有 {len(issues)} 個問題", *issues]
        annotations = [f"::error title=每日節目檢查::{issue}" for issue in issues]
        return "\n".join(lines), annotations

    dur_parts = []
    for spec in PODCAST_FEEDS:
        sec = durations.get(spec.lang)
        if sec is not None:
            dur_parts.append(f"{spec.label} {sec} 秒")
    lines = [f"今天（{md}）四種語言和日報都正常"]
    if dur_parts:
        lines.append("各語言長度：" + "、".join(dur_parts))
    return "\n".join(lines), []
