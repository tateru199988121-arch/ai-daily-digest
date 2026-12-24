"""每日通勤 AI Podcast 多語系工廠：動態選題 → 雙人自然對談腳本（中/日/韓/英）→ Gemini 原生真人感雙人 TTS（自動備援該國雙聲線 edge-tts）。"""

from __future__ import annotations

import argparse
import asyncio
import base64
from collections.abc import Callable
from datetime import date, datetime
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
from typing import Any
import unicodedata
import wave
from zoneinfo import ZoneInfo

import httpx

from store.digests import read_digest
from core.lang_check import foreign_sentences, strip_foreign_sentences, title_prefix_ok
from core.lang_check import phrase_fits_lang as _phrase_fits_lang
from core.podcast_files import podcast_files
from core.score import importance
from llm.gemini import FALLBACK_GEMINI_MODELS

TAIPEI_TZ = ZoneInfo("Asia/Taipei")

SPEAKER_A = "小晴"
SPEAKER_B = "阿凱"

DEFAULT_GEMINI_SCRIPT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_GEMINI_TTS_MODELS = (
    "gemini-3.8-flash-lite-tts",
    "gemini-3.8-flash-tts",
    "gemini-3.1-flash-tts-preview",
)

LANG_CONFIGS: dict[str, dict[str, Any]] = {
    "zh-TW": {
        "code": "zh-TW",
        "suffix": "",
        "label": "🇹🇼 中文",
        "rss_lang": "zh-tw",
        "speaker_a": "Maya",
        "speaker_b": "Liam",
        "legacy_speakers": ("小晴", "阿凱"),
        "gemini_voice_a": "Aoede",
        "gemini_voice_b": "Puck",
        "edge_voice_a": "zh-TW-HsiaoChenNeural",
        "edge_voice_b": "zh-TW-YunJheNeural",
        "title_tpl": "AI 每日日報 {date}",
        "short_brand": "AI 每日日報",
        "show_title": "AI 每日日報 · 通勤雙人 Podcast",
        "show_desc": "每天台灣時間 07:00 更新，依當日重要新聞動態調整片長，由 AI 雙人自然台灣口語帶你掌握全球 AI 關鍵突破。（本節目使用 AI 語音合成）",
        "tts_style_prompt": "請以發音標準、咬字清晰且自然親切的現代台灣華語（台北都會質感科技 Podcast 風格）朗讀以下雙人對談；語調生動有節奏感、像兩位專業科技主持人輕鬆對談，切勿帶有厚重地方腔調或刻意兒化音，也不要有機器朗讀感：",
        "script_instruction": (
            "請用自然現代的**繁體中文（台灣華語）**撰寫「Maya（女，主講）」與「Liam（男，資深工程師）」的雙人 Podcast 對談。"
            "每行必須以 `Maya：` 或 `Liam：` 開頭。開場第一句請自然帶過「本節目由 AI 語音為您播報」，並以英文名字 Maya 與 Liam 自我介紹與互稱。"
            "把相關新聞串成主題自然聊天，穿插口語互動與技術／產業觀點；若有台灣上架、台灣企業或半導體供應鏈相關在地消息，請自然重點提及。不要條列唸稿、不要 Markdown、不要舞台括號、不要網址。"
            "總字數必須落在輸入 JSON 的 target_length 範圍內，寧可多不要少；若字數不足請加深討論（背景、影響、不同看法、台灣讀者例子），不要灌水或重複。"
        ),
        "char_ranges": ((3500, 3800), (3500, 3800), (3500, 3800)),
        "chars_per_sec": 4.4,
    },
    "ja": {
        "code": "ja",
        "suffix": "-ja",
        "label": "🇯🇵 日本語",
        "rss_lang": "ja",
        "speaker_a": "Maya",
        "speaker_b": "Liam",
        "gemini_voice_a": "Aoede",
        "gemini_voice_b": "Puck",
        "edge_voice_a": "ja-JP-NanamiNeural",
        "edge_voice_b": "ja-JP-KeitaNeural",
        "title_tpl": "AIデイリー速報 {date}",
        "short_brand": "AIデイリー速報",
        "show_title": "AI デイリー速報 · 通勤AIポッドキャスト",
        "show_desc": "世界の最新AIニュースを毎朝わかりやすく日本語の掛け合いで解説する通勤ポッドキャスト。（本番組はAI音声で配信しています）",
        "tts_style_prompt": "以下の日本語ポッドキャストの掛け合いを、自然で親しみやすい会話調・適度な間と抑揚で読み上げてください（機械的な棒読みは禁止）：",
        "script_instruction": (
            "自然な**日本語**で、テック系ポッドキャストのホスト「Maya（女性・進行役）」と「Liam（男性・シニアエンジニア）」の掛け合い台本を作成してください。"
            "各発言行は必ず `Maya：` または `Liam：` で始めてください。冒頭で「AI音声でお届けします」と自然に一言入れ、ホスト名は Maya（マヤ）と Liam（リアム）と名乗ってください。"
            "関連ニュースをまとめて会話のように深掘りし、日本国内でのサービス提供開始・日本企業導入・日本のエンジニアやビジネスパーソンへの影響も積極的に語ってください。Markdown記号・ト書き括弧・URLは一切書かないでください。"
            "総文字数は必ず入力JSONの target_length の範囲内に収め、短すぎるよりは多めにしてください。不足する場合は水増しや繰り返しをせず、背景・影響・異なる視点の議論を深掘りして補ってください。"
        ),
        "char_ranges": ((3950, 4250), (3950, 4250), (3950, 4250)),
        "chars_per_sec": 5.2,
    },
    "ko": {
        "code": "ko",
        "suffix": "-ko",
        "label": "🇰🇷 한국어",
        "rss_lang": "ko",
        "speaker_a": "Maya",
        "speaker_b": "Liam",
        "gemini_voice_a": "Aoede",
        "gemini_voice_b": "Puck",
        "edge_voice_a": "ko-KR-SunHiNeural",
        "edge_voice_b": "ko-KR-InJoonNeural",
        "title_tpl": "AI 데일리 브리핑 {date}",
        "short_brand": "AI 데일리 브리핑",
        "show_title": "AI 데일리 브리핑 · 출근길 AI 팟캐스트",
        "show_desc": "글로벌 최신 AI 뉴스와 오픈소스 트렌드를 매일 아침 자연스러운 한국어 대담으로 전해드립니다. (본 방송은 AI 음성으로 제작되었습니다)",
        "tts_style_prompt": "다음 한국어 테크 팟캐스트 대화를 자연스러운 호흡과 억양, 친근한 대화체로 읽어주세요 (기계적인 낭독 금지):",
        "script_instruction": (
            "자연스러운 **한국어**로 테크 팟캐스트 진행자 'Maya(여성, 메인 진행)'와 'Liam(남성, 시니어 개발자)'의 대담 대본을 작성하세요. "
            "모든 대사는 반드시 `Maya：` 또는 `Liam：`으로 시작해야 합니다. 오프닝에 'AI 음성으로 전해드리는 방송입니다'를 자연스럽게 포함하고, 진행자 이름은 영어 이름 Maya(마야)와 Liam(리암)으로 소개하세요. "
            "관련 뉴스들을 주제별로 엮어 개발자와 업계 관점에서 깊이 있게 대화하고, 한국 출시 소식·국내 기업 및 한국 사용자에게 미치는 영향도 자연스럽게 강조하세요. 마크다운 기호, 괄호 지문, URL은 절대 넣지 마세요. "
            "전체 글자 수는 반드시 입력 JSON의 target_length 범위 안에 들어가야 하며, 부족한 것보다 넉넉한 편이 낫습니다. 분량이 부족하면 반복이나 군더더기 없이 배경·영향·다양한 관점을 더 깊이 논의해 채우세요."
        ),
        "char_ranges": ((3750, 4050), (3750, 4050), (3750, 4050)),
        "chars_per_sec": 4.8,
    },
    "en": {
        "code": "en",
        "suffix": "-en",
        "label": "🇺🇸 English",
        "rss_lang": "en-us",
        "speaker_a": "Maya",
        "speaker_b": "Liam",
        "gemini_voice_a": "Aoede",
        "gemini_voice_b": "Puck",
        "edge_voice_a": "en-US-AriaNeural",
        "edge_voice_b": "en-US-GuyNeural",
        "title_tpl": "AI Daily Briefing {date}",
        "short_brand": "AI Daily Briefing",
        "show_title": "AI Daily Briefing · Global & Asia Tech Podcast",
        "show_desc": "Daily commuter AI podcast covering frontier model releases, open-source breakthroughs, and Asia hardware supply-chain signals. Hosted by AI voices.",
        "tts_style_prompt": "Perform this two-host tech podcast dialogue in natural, warm, conversational American English with lively pacing and realistic pauses:",
        "script_instruction": (
            "Write a natural, engaging two-host **English** tech podcast script between 'Maya' (female host) and 'Liam' (male senior AI engineer), "
            "highlighting frontier releases, open-source tools, and Asia/global supply-chain implications. "
            "Every turn MUST start with `Maya：` or `Liam：` (with a full-width or standard colon). "
            "Briefly disclose at the intro that the show is hosted by AI voices. "
            "Group related stories naturally into a real conversation; no markdown symbols, no stage directions in brackets, and no URLs. "
            "Total length MUST fall within the input JSON's target_length range—err on the longer side rather than coming up short; if more length is needed, deepen the discussion (background, impact, contrasting viewpoints, concrete examples) instead of padding or repeating."
        ),
        "char_ranges": ((7900, 8600), (7900, 8600), (7900, 8600)),
        "chars_per_sec": 13.5,
    },
}

GEMINI_ENDPOINT = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)


def get_lang_config(lang: str) -> dict[str, Any]:
    cleaned = (lang or "zh-TW").strip()
    if cleaned not in LANG_CONFIGS:
        raise ValueError(f"不支援的語言：{lang}（支援：{', '.join(LANG_CONFIGS)}）")
    return LANG_CONFIGS[cleaned]


REGIONAL_SOURCES: dict[str, set[str]] = {
    "zh-TW": {"rss:inside_tw", "rss:technews_ai", "rss:ithome_ai"},
    "ja": {"rss:jp_itmedia_ai", "rss:jp_publickey", "rss:jp_gigazine"},
    "ko": {"rss:kr_aitimes", "rss:kr_zdnet", "rss:kr_geeknews"},
    "en": set(),
}
ALL_REGIONAL_LOCAL_SOURCES: set[str] = (
    REGIONAL_SOURCES["zh-TW"] | REGIONAL_SOURCES["ja"] | REGIONAL_SOURCES["ko"]
)

# 旗艦模型發表（2026-12-24 使用者指示）：旗艦模型必進頭條，不得被其他新聞擠掉。
# 起因：2026-12-22 中文版選稿把 GPT-Ada（score 8）擠掉、選了半導體代理婚禮新聞。
# 模型名須帶版本號或代號（Gemini Helium 這類效率級代號不算），只用 ASCII 邊界，
# 因為中日韓文字常緊貼模型名。
_FLAGSHIP_VERSION = r"\s*(\d{1,2}(?:\.\d+)?)(?![A-Za-z0-9])"
_FLAGSHIP_MODELS = (
    # (實驗室名稱, 模型名)
    (r"openai", r"GPT-(\d{1,2}(?:\.\d+)?|(?-i:[A-Z][a-z]+))(?![A-Za-z0-9])"),
    (r"anthropic|앤스로픽|アンソロピック",
     r"Claude(?:\s*(?:Opus|Sonnet|Haiku|Fable))?" + _FLAGSHIP_VERSION),
    (r"google|谷歌|구글|グーグル", r"Gemini" + _FLAGSHIP_VERSION),
    (r"(?<![a-z])x\.?ai(?![a-z])", r"Grok" + _FLAGSHIP_VERSION),
    (r"(?<![a-z])meta(?![a-z])", r"Llama" + _FLAGSHIP_VERSION),
)
_FLAGSHIP_FAMILIES = ("gpt-", "claude ", "gemini ", "grok ", "llama ")
_FLAGSHIP_RELEASE_RE = re.compile(
    r"推出|發布|發表|開放|上線|登場|亮相|新模型|未公開|尚未發布"
    r"|launch|releas|announc|unveil|introduc|debut",
    re.IGNORECASE,
)
# 模型名前面（同一子句）出現這些詞，代表它是比較對象或被別人搭載，不是這則的主角
_FLAGSHIP_OBJECT_RE = re.compile(
    r"(?:超越|超過|勝過|擊敗|打敗|贏過)(?!前代|上一代|前一代)"
    r"|低於|高於|優於|對標|比肩|媲美|叫板|追平|直追|逼近|直逼|不輸"
    r"|相比|相較|對比|比起|比(?=\s*(?:OpenAI|Anthropic|Google|xAI|Meta|GPT|Claude|Gemini|Grok|Llama))"
    r"|搭載|採用|導入|整合|接入|串接|基於|改用"
    r"|\b(?:beats?|beating|outperform\w*|surpass\w*|rivals?|vs|versus|than|compared)\b",
    re.IGNORECASE,
)
# 模型名後面緊接這些詞，同樣是拿它當比較基準
_FLAGSHIP_YARDSTICK_RE = re.compile(
    r"^[^與和]{0,8}?(?:同分|同級|相當)|^\s*(?:級|等級|水準|-level|-class|を超|超え|に匹敵|並み|보다|급|를 제치|를 능가)"
)
_CLAUSE_BREAK_RE = re.compile(r"[，,。；;：:！!？?|｜—]")
_FLAGSHIP_SLOTS = 3


def _mentioned_release(title: str) -> list[tuple[str, str, int]]:
    """標題裡作為發表主角的旗艦模型：[(模型鍵, 實驗室樣式, 出現位置)]。"""
    found: list[tuple[str, str, int]] = []
    for family, (lab, model) in zip(_FLAGSHIP_FAMILIES, _FLAGSHIP_MODELS):
        for match in re.finditer(r"(?<![A-Za-z])" + model, title, re.IGNORECASE):
            before = _CLAUSE_BREAK_RE.split(title[: match.start()])[-1]
            after = _CLAUSE_BREAK_RE.split(title[match.end() :])[0]
            clause = before + match.group(0) + after
            if (
                not _FLAGSHIP_RELEASE_RE.search(clause)
                or _FLAGSHIP_OBJECT_RE.search(before)
                or _FLAGSHIP_YARDSTICK_RE.search(after)
            ):
                continue
            version = re.sub(r"\.0$", "", match.group(1).lower())
            found.append((family + version, lab, match.start()))
    return sorted(found, key=lambda item: item[2])


def _flagship_key(title: str) -> str | None:
    """旗艦模型發表的模型鍵（如 claude 5.6、gpt-ada）。

    實驗室須寫在模型名之前；模型名是子句開頭時（「GPT-7 登場，OpenAI…」），寫在哪都算。
    """
    for key, lab, position in _mentioned_release(title):
        leads = not _CLAUSE_BREAK_RE.split(title[:position])[-1].strip(" 「『【《“‘\"'")
        if re.search(lab, title if leads else title[:position], re.IGNORECASE):
            return key
    return None


def _is_flagship_release(entry: dict[str, Any]) -> bool:
    """score>=8 且標題是旗艦模型發表。"""
    return importance(entry.get("score")) >= 8 and _flagship_key(str(entry.get("title") or "")) is not None


def select_podcast_entries(
    issue: dict[str, Any], *, lang: str = "zh-TW"
) -> list[dict[str, Any]]:
    """依語言動態挑選今日值得播報的新聞：兼顧全球焦點與各語系在地 AI 新聞（台/日/韓各保底 2~3 則在地焦點）。"""
    raw_entries = issue.get("entries") if isinstance(issue.get("entries"), list) else []
    entries = [e for e in raw_entries if isinstance(e, dict)]
    if not entries:
        return []

    local_sources = REGIONAL_SOURCES.get(lang, set())
    other_local_sources = ALL_REGIONAL_LOCAL_SOURCES - local_sources

    def _score(entry: dict[str, Any]) -> int:
        return importance(entry.get("score"))

    def _rel_count(entry: dict[str, Any]) -> int:
        rel = entry.get("related")
        return len(rel) if isinstance(rel, list) else 0

    prev_topics = issue.get("_prev_topics") if isinstance(issue.get("_prev_topics"), dict) else None

    # 旗艦發表：同一模型只留一則（優先本地或國際來源），最多保底 3 個模型。
    # 「昨天報過」只認同語言實際播出紀錄，不用模糊比對，否則新版本會被當成後續。
    aired = set(prev_topics.get("flagships") or ()) if prev_topics else set()
    releases: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        if _is_flagship_release(entry):
            releases.setdefault(_flagship_key(str(entry.get("title"))) or "", []).append(entry)

    def _report_rank(entry: dict[str, Any]) -> tuple[int, bool, int, str]:
        source = str(entry.get("source") or "")
        return (_score(entry), source not in other_local_sources, _rel_count(entry),
                str(entry.get("published_at") or ""))

    best = {key: max(group, key=_report_rank) for key, group in releases.items()}
    duplicates = {id(e) for key, group in releases.items() for e in group if e is not best[key]}
    guaranteed = {
        id(e)
        for e in sorted(
            (e for key, e in best.items() if key not in aired), key=_report_rank, reverse=True
        )[:_FLAGSHIP_SLOTS]
    }
    for entry in entries:
        entry.pop("_follow_up", None)  # 同一份日報會連續替多個語言選稿

    def _rank(entry: dict[str, Any]) -> tuple[bool, int, int]:
        """(保底, 有效分, 保底之間的原始分)。"""
        if id(entry) in guaranteed:
            return True, 10, _score(entry)
        return False, _effective_score(entry), 0

    def _effective_score(entry: dict[str, Any]) -> int:
        base = _score(entry)
        rel_count = _rel_count(entry)
        src = str(entry.get("source") or "")
        bonus = 0
        if rel_count >= 1 and base >= 6:
            bonus += 1
        if src in local_sources and base >= 6:
            bonus = max(bonus, 1)
        score = min(10, base + bonus)
        # 跨日去重：昨日頭條事件的後續報導降權，避免連續兩天同一頭條
        if _is_follow_up(str(entry.get("title") or ""), prev_topics):
            entry["_follow_up"] = True
            score = max(0, score - 3)
        return score

    # 排除其他地區的純在地中低分新聞（除非是 >= 9 分的跨國特大新聞或保底的旗艦發表）
    eligible = [
        e
        for e in entries
        if id(e) not in duplicates
        and (
            str(e.get("source") or "") not in other_local_sources
            or _score(e) >= 9
            or id(e) in guaranteed
        )
    ]
    if not eligible:
        eligible = entries

    ranked = sorted(
        eligible,
        key=lambda e: (
            *_rank(e),
            _rel_count(e),
            str(e.get("published_at") or ""),
        ),
        reverse=True,
    )

    if all(_score(e) == 0 for e in entries):
        return ranked[: min(9, len(ranked))]

    high = [e for e in ranked if _rank(e)[1] >= 8]
    if len(high) >= 4:
        target_cap = 9
        pool = high
    else:
        mid = [e for e in ranked if _rank(e)[1] >= 7]
        if len(mid) >= 3:
            target_cap = 6
            pool = mid
        else:
            target_cap = min(3, len(ranked))
            pool = ranked

    # 讓台/日/韓各自語言保底納入最多 3 則高品質在地新聞（分數 >= 7 或合報 >= 6），其餘配額給全球高分焦點
    if local_sources and target_cap >= 6:
        local_candidates = [
            e
            for e in ranked
            if str(e.get("source") or "") in local_sources
            and (_score(e) >= 7 or (_score(e) >= 6 and _rel_count(e) >= 1))
        ][:3]
        picked: list[dict[str, Any]] = []
        seen_urls: set[str] = set()
        for entry in local_candidates:
            u = str(entry.get("url") or id(entry))
            if u not in seen_urls:
                picked.append(entry)
                seen_urls.add(u)
        for entry in pool:
            if len(picked) >= target_cap:
                break
            u = str(entry.get("url") or id(entry))
            if u not in seen_urls:
                picked.append(entry)
                seen_urls.add(u)
        # 依重要度排序呈現，但保留已選入的在地焦點
        return sorted(
            picked[:target_cap],
            key=lambda e: (*_rank(e), str(e.get("published_at") or "")),
            reverse=True,
        )

    return pool[:target_cap]


def target_char_range(item_count: int, lang: str = "zh-TW") -> tuple[int, int]:
    """依當日重要新聞則數與語言動態決定播報字數。"""
    cfg = get_lang_config(lang)
    r_small, r_med, r_large = cfg["char_ranges"]
    if item_count <= 3:
        return r_small
    if item_count <= 6:
        return r_med
    return r_large


def _extract_short_topic_phrase(title: str, max_len: int = 18) -> str:
    cleaned = re.sub(r"[「」『』【】\[\]\(\)（）\"'`]+", "", (title or "").strip())
    segments = [s.strip() for s in re.split(r"[：:|｜—–，,。！？!?]|\s-\s", cleaned) if s.strip()]
    cleaned = segments[0] if segments else ""
    # 「GitHub 熱門 AI 專案：n8n ...」這類泛稱前綴，改取冒號後的實質主題
    if len(segments) > 1 and re.search(r"(專案|新聞|快訊|焦點|動態)$", cleaned):
        cleaned = segments[1]
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[:max_len].rstrip()


# --- 跨日主題去重：避免連續兩天用同一事件當頭條、標題寫得太像 ---
_ENTITY_RE = re.compile(r"[A-Za-z][A-Za-z0-9.\-]{1,}")
_CJK_RUN_RE = re.compile(r"[一-鿿぀-ヿ가-힯]{2,}")


def _topic_tokens(text: str) -> tuple[set[str], set[str]]:
    """抽出主題比對用的 (英文實體詞, 中日韓二元組)。"""
    entities = {
        m.group(0).lower().strip(".-")
        for m in _ENTITY_RE.finditer(text or "")
        if len(m.group(0).strip(".-")) >= 2
    }
    bigrams: set[str] = set()
    for run in _CJK_RUN_RE.findall(text or ""):
        bigrams.update(run[i : i + 2] for i in range(len(run) - 1))
    return entities, bigrams


def _flagship_mentions(issue: dict[str, Any], picked_urls: set[str]) -> set[str]:
    return {
        key
        for entry in issue.get("entries", [])
        if isinstance(entry, dict) and str(entry.get("url")) in picked_urls
        for key, _, _ in _mentioned_release(str(entry.get("title") or ""))
    }


def _aired_urls(podcast_dir: Path, stem: str) -> set[str]:
    """該語言那一集實際講過的新聞網址；沒有那一集就是空集合。"""
    try:
        meta = json.loads((podcast_dir / f"{stem}.json").read_text(encoding="utf-8"))
        return {str(url) for url in meta.get("picked_urls") or []}
    except (OSError, ValueError, AttributeError, TypeError):
        return set()


def _has_episode_history(podcast_dir: Path, lang: str) -> bool:
    pattern = r"\d{4}-\d{2}-\d{2}" + re.escape(get_lang_config(lang)["suffix"])
    return any(re.fullmatch(pattern, path.stem) for path in podcast_dir.glob("*.json"))


def load_previous_topics(
    issue_date: str,
    output_dir: Path,
    *,
    lang: str = "zh-TW",
    podcast_dir: Path | None = None,
    lookback_days: int = 2,
    top_n: int = 6,
) -> dict[str, Any]:
    """讀前 1~2 天的 issue JSON，彙整昨日頭條主題（供跨日去重與標題避重）。"""
    from datetime import date as _date, timedelta

    entities: set[str] = set()
    bigrams: set[str] = set()
    phrases: list[str] = []
    flagships: set[str] = set()
    try:
        base = _date.fromisoformat(str(issue_date)[:10])
    except ValueError:
        return {"entities": entities, "bigrams": bigrams, "phrases": phrases, "flagships": flagships}
    for back in range(1, lookback_days + 1):
        prev_path = Path(output_dir) / f"{(base - timedelta(days=back)).isoformat()}.json"
        if not prev_path.is_file():
            continue
        try:
            prev_issue = json.loads(prev_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        # 用昨日實際播報選出的重點當昨日頭條（原始分數跨來源不可比，如 GitHub 星數）
        prev_picked = select_podcast_entries(prev_issue, lang="zh-TW")
        if not prev_picked:
            prev_entries = [
                e for e in prev_issue.get("entries", []) if isinstance(e, dict)
            ]
            prev_picked = sorted(
                prev_entries,
                key=lambda e: importance(e.get("score")),
                reverse=True,
            )
        # 昨天講過的旗艦：以該語言播出紀錄為準（缺播的日子不算講過）；
        # 完全沒有任何紀錄時，才用日報選稿推算
        episodes = Path(podcast_dir) if podcast_dir else Path(output_dir) / "podcast"
        flagships |= _flagship_mentions(
            prev_issue,
            _aired_urls(episodes, _podcast_stem(prev_path.stem, lang))
            if _has_episode_history(episodes, lang)
            else {str(entry.get("url")) for entry in prev_picked},
        )
        for entry in prev_picked[:top_n]:
            title = str(entry.get("title") or "")
            e_tokens, b_tokens = _topic_tokens(title)
            entities |= e_tokens
            bigrams |= b_tokens
            phrase = _extract_short_topic_phrase(title)
            if phrase and phrase not in phrases:
                phrases.append(phrase)
    return {"entities": entities, "bigrams": bigrams, "phrases": phrases[:8], "flagships": flagships}


_HUMOR_RULE_ZH = (
    "整集 2～3 處，分散在對談裡。笑點是概念的載體，每個笑點綁一個當下聊的概念。"
    "從當則新聞或長期使用 AI 的上班族在工作、通勤時的日常取材，"
    "用荒謬或貼切的生活場景把抽象概念演給聽眾看。"
    "一位主持人順口帶出畫面，另一位接一句，兩人可以互相吐槽或自嘲，隨即回到資訊本身，講清楚「這對你有什麼影響」。"
    "手法示例（不要原句照抄）：把可隨時喊停的 AI 代理人比作「動作超快的實習生」，"
    "你拍拍他的肩膀，他就停下來等你改指令。把權限邊界演成你交代他整理辦公桌，卻有一格「不能開的抽屜」。"
    "不另開笑話段落，不套用現成段子，不冷笑話連發，不諧音梗過量。"
    "裁員、資安事故、傷亡等嚴肅新聞不開玩笑，整集都嚴肅時可以少放，必要時省略。"
    "不拿特定個人或族群開玩笑，不得編造或扭曲新聞事實，絕不為了好笑犧牲正確性。"
)

OPENING_STYLES = (
    "headline_hook",
    "question",
    "follow_up_callback",
    "one_takeaway",
)

_OPENING_STYLE_ZH = {
    "headline_hook": "開場型態：直接拋今天最大條新聞的具體事實當鉤子（例如先講結果或數字），第二句才自我介紹，不要先寒暄。",
    "question": "開場型態：用一個跟今天頭條有關、聽眾會有感的問題開場，另一位主持人接話回答或吐槽，再自然帶入自我介紹。",
    "follow_up_callback": "開場型態：先接續昨天的話題（點明「昨天聊到…今天有後續」），用新進展當鉤子；若今天沒有明顯後續新聞，改用今天頭條的具體事實開場。",
    "one_takeaway": "開場型態：先用一句話給出「今天最值得記住的一件事」，再展開；不要先寒暄或報流水帳。",
}

_OPENING_STYLE_EN = {
    "headline_hook": "Opening style: lead with the concrete fact or number from today's biggest story as the hook; introduce yourselves in the second exchange, no small talk first.",
    "question": "Opening style: open with a relatable question tied to today's top story; the other host answers or jokes back, then slide into introductions.",
    "follow_up_callback": "Opening style: start by following up on yesterday's topic (name it explicitly) with today's new development as the hook; if there is no clear follow-up story, lead with today's top concrete fact instead.",
    "one_takeaway": "Opening style: state the single most memorable takeaway of today in one sentence first, then expand; no small talk or rundown first.",
}

_BANNED_OPENING_PHRASES_ZH = "資訊量超大、資訊量真的很大、目不暇給、眼花撩亂、重磅消息、大洗牌、集體開外掛"


def opening_style_for_date(issue_date: str) -> str:
    """依日期決定今日開場型態（四種輪替，避免天天同模板）。"""
    from datetime import date as _date

    try:
        d = _date.fromisoformat(str(issue_date)[:10])
    except ValueError:
        return OPENING_STYLES[0]
    return OPENING_STYLES[d.toordinal() % len(OPENING_STYLES)]


def load_previous_openings(
    issue_date: str, podcast_dir: Path, *, lang: str = "zh-TW", lookback_days: int = 3
) -> list[str]:
    """讀前幾天同語言集數的開場白（前兩輪對話），供開場跨日避重。"""
    from datetime import date as _date, timedelta

    openings: list[str] = []
    try:
        base = _date.fromisoformat(str(issue_date)[:10])
    except ValueError:
        return openings
    for back in range(1, lookback_days + 1):
        prev_date = (base - timedelta(days=back)).isoformat()
        meta_path = Path(podcast_dir) / f"{_podcast_stem(prev_date, lang)}.json"
        if not meta_path.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        script = str(meta.get("script") or "")
        if not script:
            continue
        turns = parse_dialogue_turns(script, lang=lang)
        if not turns:
            continue
        opening = " ".join(text for _, text in turns[:2]).strip()
        if opening:
            openings.append(opening[:220])
    return openings


_GENERIC_ENTITIES = {
    "ai", "github", "google", "openai", "meta", "microsoft", "apple",
    "the", "new", "top", "best", "how", "what", "why", "use", "using",
}


def _is_follow_up(title: str, prev: dict[str, Any] | None) -> bool:
    """判斷今日新聞是否為昨日頭條事件的後續（實體重疊且主題詞重疊達門檻）。"""
    if not prev:
        return False
    entities, bigrams = _topic_tokens(title)
    shared_entities = (entities & set(prev.get("entities") or set())) - _GENERIC_ENTITIES
    if len(shared_entities) >= 2:
        return True
    if len(shared_entities) == 1 and bigrams:
        prev_bigrams = set(prev.get("bigrams") or set())
        overlap = len(bigrams & prev_bigrams) / len(bigrams)
        return overlap >= 0.30
    return False


def _shorten_title_prefix(text: str, limit: int = 60) -> str:
    if len(text) <= limit:
        return text
    head = text[:limit]
    cut = max((i for i in range(20, len(head)) if head[i] in "，、；：,;:・"), default=-1)
    if cut < 0:
        cut = max((i for i in range(20, len(head)) if head[i].isspace()), default=limit)
    head = head[:cut]
    start, end = 0, len(head)
    while start < end and (head[start].isspace() or unicodedata.category(head[start]).startswith("P")):
        start += 1
    while start < end and (head[end - 1].isspace() or unicodedata.category(head[end - 1]).startswith("P")):
        end -= 1
    return head[start:end]


def _episode_title_prefix(text: str, lang: str) -> str:
    prefix = _shorten_title_prefix(text.split("｜", 1)[0].strip())
    if not prefix or title_prefix_ok(lang, prefix):
        return prefix
    suffix = {"ja": "の最新動向", "ko": " 최신 동향"}.get(lang)
    if suffix and title_prefix_ok("en", prefix):
        return _shorten_title_prefix(prefix, limit=60 - len(suffix)) + suffix
    return ""


def build_seo_episode_title(
    issue_date: str,
    picked: list[dict[str, Any]],
    *,
    lang: str = "zh-TW",
    keywords: list[str] | None = None,
    ai_title: str = "",
    prev_topics: dict[str, Any] | None = None,
) -> str:
    """產出含當天最火 AI 關鍵字的 Podcast SEO 單集標題（供 Spotify / Apple / YouTube 搜尋曝光）。"""
    cfg = get_lang_config(lang)
    short_date = issue_date[5:].replace("-", "/") if len(issue_date) >= 10 else issue_date
    brand = cfg.get("short_brand") or cfg["title_tpl"].format(date=issue_date)
    cleaned_ai = re.sub(r"\s+", " ", (ai_title or "")).strip(" \t\r\n#*「」\"'")
    # 語言檢查：AI 標題若不是目標語言（例如英文集數拿到中文標題），視同缺失走備援
    if cleaned_ai and not _phrase_fits_lang(cleaned_ai, lang):
        cleaned_ai = ""
    # 跨日避重：AI 標題若與昨日頭條主題高度重疊，改用今日重點組標題
    if cleaned_ai and prev_topics and _is_follow_up(cleaned_ai, prev_topics):
        cleaned_ai = ""
    if cleaned_ai and len(cleaned_ai) >= 8:
        hook = _episode_title_prefix(cleaned_ai, lang)
        if hook:
            _, separator, ending = cleaned_ai.partition("｜")
            dated_title = f"{hook}{separator}{ending}"
            if short_date in dated_title or issue_date in dated_title:
                return dated_title
            return f"{hook}｜{brand} {short_date}"

    sep = "、" if lang == "zh-TW" else ("・" if lang in ("ja", "ko") else ", ")
    phrases: list[str] = []
    seen_lower: set[str] = set()
    # 組標題時優先用非後續報導的重點，避免標題又回到昨日頭條
    non_follow = [e for e in picked if not e.get("_follow_up")]
    phrase_source = (non_follow if len(non_follow) >= 2 else picked)[:3]
    for entry in phrase_source:
        p = _extract_short_topic_phrase(str(entry.get("title") or ""), max_len=20 if lang != "en" else 28)
        # 語言檢查：來源標題多為中文，非中文集數只收符合目標語言的片語
        if p and _phrase_fits_lang(p, lang) and p.lower() not in seen_lower:
            phrases.append(p)
            seen_lower.add(p.lower())
    if len(phrases) < 2 and keywords:
        for kw in keywords[:3]:
            k = str(kw).strip()
            if k and _phrase_fits_lang(k, lang) and k.lower() not in seen_lower:
                phrases.append(k)
                seen_lower.add(k.lower())
            if len(phrases) >= 3:
                break
    hook = _episode_title_prefix(sep.join(phrases[:3]), lang)
    if not hook:
        return cfg["title_tpl"].format(date=issue_date)
    return f"{hook}｜{brand} {short_date}"


def extract_title_and_script(raw_text: str) -> tuple[str, str]:
    """從 LLM 輸出中抽離可選首行 `TITLE: ...`，避免被 TTS 唸出來。"""
    lines = (raw_text or "").splitlines()
    title = ""
    body_lines: list[str] = []
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if idx <= 2 and not title and re.match(r"^TITLE\s*[:：]\s*", stripped, re.IGNORECASE):
            title = re.sub(r"^TITLE\s*[:：]\s*", "", stripped, flags=re.IGNORECASE).strip()
            continue
        body_lines.append(line)
    return title, "\n".join(body_lines).strip()


def _speaker_candidates(cfg: dict[str, Any]) -> list[str]:
    names = [str(cfg["speaker_a"]), str(cfg["speaker_b"])]
    for legacy in cfg.get("legacy_speakers") or ():
        if legacy not in names:
            names.append(str(legacy))
    return names


def clean_script_for_tts(raw_text: str, lang: str = "zh-TW") -> str:
    """清掉 Markdown、網址與舞台指示，並標準化雙人講者前綴。"""
    cfg = get_lang_config(lang)
    speakers = _speaker_candidates(cfg)
    _, body_only = extract_title_and_script(raw_text)
    text = re.sub(r"https?://\S+", "", body_only or "")
    text = re.sub(r"[#*`_~]+", "", text)
    text = re.sub(r"[\(（\[][^\)）\]]{0,28}[\)）\]]", "", text)
    lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        for spk in speakers:
            line = re.sub(rf"^{re.escape(spk)}\s*[:：]\s*", f"{spk}：", line)
        lines.append(line)
    return "\n".join(lines).strip()


def parse_dialogue_turns(script: str, lang: str = "zh-TW") -> list[tuple[str, str]]:
    """將腳本解析為 [(speaker, text), ...] 對話輪次。"""
    cfg = get_lang_config(lang)
    speakers = _speaker_candidates(cfg)
    turns: list[tuple[str, str]] = []
    current_speaker = speakers[0]
    for raw_line in script.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        matched = False
        for spk in speakers:
            if line.startswith(f"{spk}："):
                current_speaker = spk
                body = line[len(f"{spk}：") :].strip()
                matched = True
                break
            if line.startswith(f"{spk}:"):
                current_speaker = spk
                body = line[len(f"{spk}:") :].strip()
                matched = True
                break
        if not matched:
            body = line
        if not body:
            continue
        max_merge = 420 if lang == "en" else 220
        if turns and turns[-1][0] == current_speaker and len(turns[-1][1]) + len(body) < max_merge:
            turns[-1] = (current_speaker, turns[-1][1] + " " + body)
        else:
            turns.append((current_speaker, body))
    return turns


def build_template_script(issue: dict[str, Any], lang: str = "zh-TW") -> str:
    """確定性保底雙人對話腳本：無需 LLM 也能產生自然流暢的動態長度早報。"""
    cfg = get_lang_config(lang)
    spk_a, spk_b = (SPEAKER_A, SPEAKER_B) if lang == "zh-TW" else (cfg["speaker_a"], cfg["speaker_b"])
    issue_date = str(issue.get("date") or "today")
    picked = select_podcast_entries(issue, lang=lang)
    keywords = issue.get("keywords") if isinstance(issue.get("keywords"), list) else []
    learn = issue.get("learn") if isinstance(issue.get("learn"), dict) else None

    if lang == "en":
        lines = [
            f"{spk_a}：Good morning! Welcome to the AI Daily Briefing for {issue_date}, hosted by AI voices. I'm Maya.",
            f"{spk_b}：And I'm Liam. We picked {len(picked)} high-impact AI stories today, so let's jump right in.",
        ]
        for idx, entry in enumerate(picked):
            t = str(entry.get("title") or "").strip()
            s = str(entry.get("summary") or "").strip()
            if idx % 2 == 0:
                lines.append(f"{spk_a}：First up, {t}. {s}")
                lines.append(f"{spk_b}：That's a big signal for developers and teams building AI agents right now.")
            else:
                lines.append(f"{spk_b}：Another major headline today: {t}. {s}")
                lines.append(f"{spk_a}：Definitely one to watch closely as the ecosystem moves fast.")
        lines.append(f"{spk_a}：All original links are on our website. Have a great commute, and see you tomorrow!")
        return strip_foreign_sentences("\n".join(lines), lang)

    if lang == "ja":
        lines = [
            f"{spk_a}：おはようございます！AI音声でお届けする {issue_date} のAIデイリー速報、ミカです。",
            f"{spk_b}：ケンジです。今日は特に重要なAIニュースを {len(picked)} 件ピックアップしました。さっそく見ていきましょう。",
        ]
        for idx, entry in enumerate(picked):
            t = str(entry.get("title") or "").strip()
            s = str(entry.get("summary") or "").strip()
            spk = spk_a if idx % 2 == 0 else spk_b
            lines.append(f"{spk}：続いての注目ニュースです。{t}。{s}")
        lines.append(f"{spk_a}：詳しい原文リンクはサイトにまとめてあります。今日も良い一日を！")
        return strip_foreign_sentences("\n".join(lines), lang)

    if lang == "ko":
        lines = [
            f"{spk_a}：안녕하세요! AI 음성으로 전해드리는 {issue_date} AI 데일리 브리핑, 지은입니다.",
            f"{spk_b}：민수입니다. 오늘은 꼭 알아야 할 핵심 AI 소식 {len(picked)} 가지를 골라왔습니다.",
        ]
        for idx, entry in enumerate(picked):
            t = str(entry.get("title") or "").strip()
            s = str(entry.get("summary") or "").strip()
            spk = spk_a if idx % 2 == 0 else spk_b
            lines.append(f"{spk}：다음 주요 소식입니다. {t}. {s}")
        lines.append(f"{spk_a}：모든 원문 링크는 웹사이트에서 확인하실 수 있습니다. 좋은 하루 보내세요!")
        return strip_foreign_sentences("\n".join(lines), lang)

    lines = [
        f"{spk_a}：哈囉大家早安，歡迎收聽由 AI 語音為您播報的 {issue_date} AI 每日日報通勤早報，我是小晴。",
        f"{spk_b}：早安，我是阿凱。今天總共幫大家挑出 {len(picked)} 則最關鍵的 AI 動態，份量滿紮實的，我們直接切重點來聊吧！",
    ]
    for idx, entry in enumerate(picked):
        title = str(entry.get("title") or "").strip()
        summary = str(entry.get("summary") or "").strip()
        category = str(entry.get("category") or "AI").strip()
        if idx % 2 == 0:
            lines.append(f"{spk_a}：先來看這則跟{category}有關的焦點，{title}。{summary}")
            lines.append(f"{spk_b}：沒錯，這件事其實滿值得持續追蹤，對接下來整個生態系的發展影響不小。")
        else:
            lines.append(f"{spk_b}：接著換我分享這則也很受矚目的消息，{title}。{summary}")
            lines.append(f"{spk_a}：對啊，現在 AI 演進的速度真的越來越快，每天通勤聽一下才不會脫節。")
    if keywords:
        kw_text = "、".join(str(k) for k in keywords[:5])
        lines.append(f"{spk_a}：另外今天討論度衝高最明顯的關鍵字包含 {kw_text}，大家可以在網站的即時快訊裡直接點標籤看細節。")
    if learn:
        l_title = str(learn.get("title") or "").strip()
        l_summary = str(learn.get("summary") or "").strip()
        lines.append(f"{spk_b}：最後聊一下今天可以學什麼，推薦大家可以去看看「{l_title}」。{l_summary}")
    lines.append(f"{spk_a}：以上就是今天的 AI 每日日報通勤對談，所有新聞的完整原文連結都在網站上。祝你通勤順利，我們明天早上見！")
    lines.append(f"{spk_b}：明天見，掰掰！")
    return "\n".join(lines)


def _prompt_payload(issue: dict[str, Any], lang: str = "zh-TW") -> str:
    cfg = get_lang_config(lang)
    picked = select_podcast_entries(issue, lang=lang)
    min_chars, max_chars = target_char_range(len(picked), lang=lang)
    slim = {
        "date": issue.get("date"),
        "language": lang,
        "selected_count": len(picked),
        "target_length": f"{min_chars}-{max_chars} chars",
        "highlights": [
            {
                "title": e.get("title"),
                "summary": e.get("summary"),
                "category": e.get("category"),
                "source": e.get("source"),
                "score": importance(e.get("score")),
                "follow_up_of_yesterday": bool(e.get("_follow_up")),
            }
            for e in picked
        ],
        "rising_keywords": (issue.get("keywords") or [])[:6],
        "learn": issue.get("learn"),
    }
    seo_rules = {
        "zh-TW": (
            "\n\nSEO 標題規定：第一行請先輸出 `TITLE: <40字內、含今天前2~3個最熱門AI關鍵字的繁體中文單集標題>`"
            "（不要加日期與節目品牌名，系統會自動補上）；第二行起才是雙人對話。"
            "結尾帶過 learn 時可提醒聽眾「原文與實作連結已放在單集資訊欄與網站」。"
        ),
        "ja": (
            "\n\nSEOタイトル規則：最初の1行目は必ず100%自然な日本語のみ（中国語の漢字表現は厳禁）で "
            "`TITLE: <38文字以内・今日の注目AIキーワード2〜3個を含む日本語タイトル>` を出力してください"
            "（日付や番組名は自動で付与されるため不要です）。2行目から2人の会話を書いてください。"
            "最後に learn に触れる際は「詳細リンクは番組の概要欄と公式サイトに掲載しています」と自然に案内してください。"
        ),
        "ko": (
            "\n\nSEO 제목 규칙: 첫 번째 줄은 반드시 100% 자연스러운 한국어(중국어 표현 금지)로 "
            "`TITLE: <38자 이내, 오늘 핵심 AI 키워드 2~3개가 들어간 한국어 에피소드 제목>`을 출력하세요"
            "(날짜와 방송명은 자동 추가되므로 넣지 마세요). 둘째 줄부터 두 진행자의 대화를 작성하세요."
            "마무리에서 learn 항목을 언급할 때 '원문과 실습 링크는 에피소드 설명란과 웹사이트에 정리해 두었습니다'라고 자연스럽게 안내하세요."
        ),
        "en": (
            "\n\nSEO Title Rule: On line 1, output `TITLE: <concise English episode title under 65 chars featuring the top 2-3 hottest AI keywords today>` "
            "(do not include the date or show name; they are appended automatically). Start the two-host dialogue on line 2. "
            "When mentioning the learn item at the end, note that all links are in the show notes and website."
        ),
    }
    seo_rule = seo_rules.get(lang, seo_rules["en"])
    prev_topics = issue.get("_prev_topics") if isinstance(issue.get("_prev_topics"), dict) else None
    prev_phrases = list(prev_topics.get("phrases") or []) if prev_topics else []
    if prev_phrases:
        prev_text = "、".join(prev_phrases[:5])
        if lang == "zh-TW":
            seo_rule += (
                f"\n\n跨日避重規定：昨日頭條主題包含「{prev_text}」。"
                "今日標題不得重用昨日的首發措辭（如「震撼登場」「正式發表」）；"
                "若今日重點是同一事件的後續（highlights 中 follow_up_of_yesterday=true），"
                "標題與開場須以「後續實測、影響、成本變化」等新角度切入，並在對話中點明這是後續發展。"
                "標題的每個宣稱都必須能在今日 highlights 中找到對應，不得加入 highlights 沒有的議題。"
            )
        else:
            seo_rule += (
                f"\n\nCross-day rule: yesterday's headline topics included: {prev_text}. "
                "Do not reuse launch-style framing for the same event; if a highlight has "
                "follow_up_of_yesterday=true, frame it as a follow-up (hands-on results, impact, cost) "
                "and say so in the dialogue. Every claim in the title must map to today's highlights."
            )
    # 開場輪替與跨日避重：依日期輪替開場型態，並避開前幾天的開場用詞與句式
    issue_date = str(issue.get("date") or "")
    style = opening_style_for_date(issue_date)
    prev_openings = issue.get("_prev_openings") if isinstance(issue.get("_prev_openings"), list) else []
    if lang == "zh-TW":
        seo_rule += (
            "\n\n開場規定（重要）："
            + _OPENING_STYLE_ZH[style]
            + f"開場禁用罐頭詞：{_BANNED_OPENING_PHRASES_ZH}；不要用「今天消息很多」這類空泛開場。"
            "自我介紹一句帶過即可（仍須自然帶過「本節目由 AI 語音為您播報」）。"
        )
        if prev_openings:
            joined = "；".join(f"「{o}」" for o in prev_openings[:3])
            seo_rule += f"前幾天的開場是：{joined}。今天的開場不得重複這些用詞、句式或結構，換一個完全不同的切入點。"
    else:
        seo_rule += (
            "\n\nOpening rules (important): "
            + _OPENING_STYLE_EN[style]
            + " Do not open with generic lines like 'so much news today' or 'a huge day for AI'; be specific."
        )
        if prev_openings:
            joined = "; ".join(f'"{o}"' for o in prev_openings[:3])
            seo_rule += f" Recent episodes opened with: {joined}. Today's opening must not reuse their wording, phrasing, or structure."
        seo_rule += (
            " The input highlights are in Chinese; the hook fact and every line must be written "
            "in the target language. Never copy Chinese sentences."
        )
    if lang == "zh-TW":
        template = (
            Path(__file__).resolve().parent.parent / "prompts" / "podcast.md"
        ).read_text(encoding="utf-8")
        intro = (
            template.replace("{humor_rule}", _HUMOR_RULE_ZH)
            + "\n\n補充規定：開場第一句請自然帶過「本節目由 AI 語音為您播報」。"
            + seo_rule
        )
    else:
        intro = cfg["script_instruction"] + seo_rule
    return intro + "\n\nInput JSON:\n" + json.dumps(slim, ensure_ascii=False, indent=2)


def _script_via_gemini(
    prompt: str,
    lang: str,
    *,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> str:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("缺少 GEMINI_API_KEY")
    primary = (os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI_SCRIPT_MODEL).strip()
    models = [primary]
    for fb in FALLBACK_GEMINI_MODELS:
        if fb not in models:
            models.append(fb)

    model_errors: dict[str, str] = {}
    for model_idx, model in enumerate(models):
        url = GEMINI_ENDPOINT.format(model=model)
        retry_delays = (5, 20, 60) if model_idx == 0 else (5,)
        max_attempts = len(retry_delays) + 1
        for attempt in range(max_attempts):
            try:
                resp = httpx.post(
                    url,
                    headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": 0.72},
                    },
                    timeout=120.0,
                )
            except (httpx.TimeoutException, TimeoutError) as exc:
                detail = _sanitize_error_detail(
                    f"{type(exc).__name__}: {exc}", api_key=api_key, limit=160
                )
                model_errors[model] = detail
                if attempt < len(retry_delays):
                    sleep_fn(retry_delays[attempt])
                    continue
                break
            except Exception as exc:
                model_errors[model] = _sanitize_error_detail(
                    f"{type(exc).__name__}: {exc}", api_key=api_key, limit=160
                )
                break

            if resp.status_code in {429, 500, 502, 503, 504}:
                snippet = _sanitize_error_detail(resp.text, api_key=api_key, limit=120)
                model_errors[model] = (
                    f"HTTP {resp.status_code}: {snippet}" if snippet else f"HTTP {resp.status_code}"
                )
                if attempt < len(retry_delays):
                    sleep_fn(retry_delays[attempt])
                    continue
                break

            if resp.status_code == 404:
                snippet = _sanitize_error_detail(resp.text, api_key=api_key, limit=120)
                model_errors[model] = f"HTTP 404: {snippet}" if snippet else "HTTP 404"
                break

            try:
                resp.raise_for_status()
                payload = resp.json()
                parts = payload.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
                ai_title, _ = extract_title_and_script(text)
                cleaned = clean_script_for_tts(text, lang=lang)
                if len(cleaned) < 200:
                    raise RuntimeError("Gemini 產出的播報腳本過短")
                if ai_title:
                    return f"TITLE: {ai_title}\n{cleaned}"
                return cleaned
            except Exception as exc:
                model_errors[model] = _sanitize_error_detail(
                    f"{type(exc).__name__}: {exc}", api_key=api_key, limit=160
                )
                break

    summary = "; ".join(f"{m} -> {model_errors.get(m, 'unknown error')}" for m in models)
    raise RuntimeError(f"Gemini 腳本模型全數失敗：{summary}")


def _script_via_agy(prompt: str, lang: str) -> str:
    result = subprocess.run(
        [
            "agy",
            "-p",
            prompt,
            "--sandbox",
            "--model",
            "gemini-4-neon-low",
            "--output-format",
            "json",
            "--print-timeout",
            "5m",
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=5 * 60,
    )
    if result.returncode != 0:
        raise RuntimeError(f"agy 結束碼 {result.returncode}")
    payload = json.loads(result.stdout)
    if not isinstance(payload, dict) or payload.get("status") != "SUCCESS":
        raise RuntimeError("agy 狀態非 SUCCESS")
    raw_resp = str(payload.get("response") or "")
    ai_title, _ = extract_title_and_script(raw_resp)
    cleaned = clean_script_for_tts(raw_resp, lang=lang)
    if len(cleaned) < 200:
        raise RuntimeError("agy 產出的播報腳本過短")
    if ai_title:
        return f"TITLE: {ai_title}\n{cleaned}"
    return cleaned


def _script_char_count(script: str) -> int:
    """計算腳本正文（不含 TITLE 行與空白）的有效字數。"""
    _, body = extract_title_and_script(script)
    return len(re.sub(r"\s+", "", body or ""))


def _has_valid_dialogue_format(script: str, lang: str = "zh-TW") -> bool:
    """檢查腳本是否維持合法雙人對談格式（含兩位講者且絕大多數非空行帶講者前綴）。"""
    cfg = get_lang_config(lang)
    speakers = _speaker_candidates(cfg)
    _, body = extract_title_and_script(script)
    lines = [line.strip() for line in (body or "").splitlines() if line.strip()]
    if len(lines) < 2:
        return False
    tagged_lines = 0
    seen_speakers: set[str] = set()
    for line in lines:
        for spk in speakers:
            if line.startswith(f"{spk}：") or line.startswith(f"{spk}:"):
                if line[len(spk) + 1 :].strip():
                    tagged_lines += 1
                    seen_speakers.add(spk)
                break
    if len(seen_speakers) < 2:
        return False
    if tagged_lines * 10 < len(lines) * 8:
        return False
    return len(parse_dialogue_turns(body, lang=lang)) >= 2


def _build_expand_prompt(
    script_body: str,
    issue: dict[str, Any],
    *,
    lang: str,
    min_chars: int,
    max_chars: int,
    current_chars: int,
) -> str:
    """組裝單次擴寫提示詞：要求保留事實與講者格式、加深現有討論，不可重複、灌水或捏造。"""
    cfg = get_lang_config(lang)
    spk_a = cfg["speaker_a"]
    spk_b = cfg["speaker_b"]
    target_length = f"{min_chars}-{max_chars} chars"
    picked = select_podcast_entries(issue, lang=lang)
    reference = {
        "date": issue.get("date"),
        "language": lang,
        "target_length": target_length,
        "highlights": [
            {
                "title": e.get("title"),
                "summary": e.get("summary"),
                "category": e.get("category"),
                "source": e.get("source"),
                "score": importance(e.get("score")),
            }
            for e in picked
        ],
        "rising_keywords": (issue.get("keywords") or [])[:6],
        "learn": issue.get("learn"),
    }

    if lang == "ja":
        instruction = (
            f"以下のポッドキャスト台本は現在約 {current_chars} 文字で、目標文字数 target_length（{target_length}、{min_chars}〜{max_chars}文字）を大きく下回っています。\n"
            f"元の台本の事実関係と形式（各行を必ず `{spk_a}：` または `{spk_b}：` で始め、Markdown記号・ト書き括弧・URLを含めない）を厳守したまま、合計 {min_chars}〜{max_chars} 文字になるよう加筆・深掘りしてください。\n"
            "【厳守ルール】\n"
            "1. 既存の話題の議論を深めること（背景・文脈、一般ユーザーとエンジニア双方への影響、2人の異なる視点や議論、日本の読者・企業にとっての具体例）。\n"
            "2. 同じ内容の繰り返し・水増し・空疎な相槌は禁止。\n"
            "3. 元の台本および入力データにない事実・数値・人物を絶対に捏造・追加しないこと。\n"
            "4. 改稿後の完全な台本全文のみを出力すること（解説や前置き不要）。"
        )
    elif lang == "ko":
        instruction = (
            f"아래 팟캐스트 대본은 현재 약 {current_chars}자로, 목표 분량 target_length({target_length}, {min_chars}~{max_chars}자)에 크게 못 미칩니다.\n"
            f"원본 대본의 사실과 형식(모든 행을 반드시 `{spk_a}：` 또는 `{spk_b}：`로 시작하고 마크다운·괄호 지문·URL 금지)을 유지하면서 전체 분량을 {min_chars}~{max_chars}자 범위로 확장하세요.\n"
            "[필수 규칙]\n"
            "1. 기존 주제의 논의를 더 깊게 확장하세요(배경 맥락, 일반 사용자와 개발자에게 미치는 영향, 두 진행자의 서로 다른 관점·토론, 한국 독자·기업 사례).\n"
            "2. 반복, 분량 늘리기(군더더기), 의미 없는 추임새를 넣지 마세요.\n"
            "3. 원본 대본과 입력 자료에 없는 사실·수치·인물을 절대 추가하거나 지어내지 마세요.\n"
            "4. 확장된 전체 대본 본문만 출력하세요(설명이나 서문 금지)."
        )
    elif lang == "en":
        instruction = (
            f"The podcast script below is currently about {current_chars} characters, well below the target_length ({target_length}, {min_chars}-{max_chars} characters).\n"
            f"Expand the script so its total length falls within {min_chars}-{max_chars} characters while strictly preserving all facts and format (every line MUST start with `{spk_a}：` or `{spk_b}：`; no markdown, no stage brackets, no URLs).\n"
            "Rules:\n"
            "1. Deepen the existing discussions: background context, concrete impact on both everyday users and engineers, differing viewpoints or friendly debate between hosts, and practical real-world examples.\n"
            "2. Do NOT repeat points or add filler/fluff.\n"
            "3. Do NOT invent or add any facts, figures, or people not present in the original script or input data.\n"
            "4. Output ONLY the complete expanded dialogue script (no commentary)."
        )
    else:
        instruction = (
            f"以下 Podcast 腳本目前約 {current_chars} 字，明顯低於目標字數範圍 target_length（{target_length}，須達 {min_chars}～{max_chars} 字）。\n"
            f"請在完全保留原腳本事實與格式（每行必須以 `{spk_a}：` 或 `{spk_b}：` 開頭，不要 Markdown、不要舞台括號、不要網址）的前提下，將原腳本擴寫至 {min_chars}～{max_chars} 字。\n"
            "硬性要求：\n"
            "1. 在現有新聞討論上加深內容：補充背景脈絡、對一般人與工程師各自的影響、兩位主持人的不同看法或小爭論、以及台灣讀者的實際例子。\n"
            "2. 絕不要重複講過的重點、不要灌水或塞客套空話。\n"
            "3. 絕不要新增原腳本與輸入資料沒有的事實、數據、金額或人物。\n"
            f"4. {_HUMOR_RULE_ZH}原稿已有的笑點也算在內，不要用笑點湊字數。\n"
            "5. 請直接輸出擴寫後的完整雙人對話腳本全文，不要加任何說明或前言。"
        )

    return (
        instruction
        + "\n\nInput JSON:\n"
        + json.dumps(reference, ensure_ascii=False, indent=2)
        + "\n\nOriginal Script:\n"
        + script_body
    )


def _expand_script_if_short(
    script: str,
    issue: dict[str, Any],
    *,
    backend: str,
    lang: str = "zh-TW",
) -> str:
    """若清理後字數低於該語言 min_chars 的 90%，以同一後端最多補寫一次；失敗、變短或格式不合皆保留原稿。"""
    if backend not in {"gemini", "agy"}:
        return script

    picked = select_podcast_entries(issue, lang=lang)
    min_chars, max_chars = target_char_range(len(picked), lang=lang)
    orig_title, orig_body = extract_title_and_script(script)
    cleaned_orig_body = clean_script_for_tts(orig_body or script, lang=lang)
    orig_chars = _script_char_count(cleaned_orig_body)

    if orig_chars * 10 >= min_chars * 9:
        return script

    expand_prompt = _build_expand_prompt(
        cleaned_orig_body,
        issue,
        lang=lang,
        min_chars=min_chars,
        max_chars=max_chars,
        current_chars=orig_chars,
    )
    try:
        if backend == "gemini":
            expanded_raw = _script_via_gemini(expand_prompt, lang=lang)
        else:
            expanded_raw = _script_via_agy(expand_prompt, lang=lang)
    except Exception as exc:
        print(
            f"提示：{backend} ({lang}) 腳本補寫失敗（{orig_chars}/{min_chars} 字），保留原腳本"
            f"（{type(exc).__name__}: {exc}）"
        )
        return script

    exp_title, exp_body_raw = extract_title_and_script(expanded_raw)
    exp_body = clean_script_for_tts(exp_body_raw or expanded_raw, lang=lang)
    exp_chars = _script_char_count(exp_body)

    if exp_chars <= orig_chars:
        print(
            f"提示：{backend} ({lang}) 腳本補寫結果未變長（{exp_chars} <= {orig_chars} 字），保留原腳本"
        )
        return script

    if not _has_valid_dialogue_format(exp_body, lang=lang):
        print(f"提示：{backend} ({lang}) 腳本補寫結果格式不合，保留原腳本")
        return script

    final_title = orig_title or exp_title
    if final_title:
        return f"TITLE: {final_title}\n{exp_body}"
    return exp_body


def generate_script(
    issue: dict[str, Any], backend: str = "gemini", lang: str = "zh-TW"
) -> tuple[str, str]:
    """依指定語言與後端產出雙人對談播報腳本；失敗時自動降級至保底口語模板。"""
    generate = {"gemini": _script_via_gemini, "agy": _script_via_agy}.get(backend)
    if generate is None:
        return build_template_script(issue, lang=lang), "template"
    prompt = _prompt_payload(issue, lang=lang)
    try:
        script = generate(prompt, lang=lang)
        script = _expand_script_if_short(script, issue, backend=backend, lang=lang)
        if lang not in {"ja", "ko", "en"}:
            return script, backend
        found = foreign_sentences(script, lang)
        if not found:
            return script, backend

        print(f"警告：{backend} ({lang}) Podcast 腳本混入非目標語言 {len(found)} 句，重新生成")
        prompt += (
            f"\n\nSTRICT LANGUAGE RULE: The previous draft contained Chinese text such as «{found[0][:40]}». "
            "The input highlights are written in Chinese: translate every fact into the target language. "
            "Never copy Chinese text. Every line must be in the target language."
        )
        script = generate(prompt, lang=lang)
        script = _expand_script_if_short(script, issue, backend=backend, lang=lang)
        found = foreign_sentences(script, lang)
        if not found:
            return script, backend

        stripped = strip_foreign_sentences(script, lang)
        if (
            _has_valid_dialogue_format(stripped, lang=lang)
            and _script_char_count(stripped) * 100 >= _script_char_count(script) * 85
        ):
            print(f"警告：{backend} ({lang}) Podcast 腳本重新生成後仍混入非目標語言，已刪除 {len(found)} 句")
            return stripped, backend
        print(f"警告：{backend} ({lang}) Podcast 腳本刪句後格式或字數不足，改用保底口語模板")
    except Exception as exc:
        print(f"警告：{backend} ({lang}) Podcast 腳本生成失敗，改用保底口語模板（{type(exc).__name__}: {exc}）")
    return build_template_script(issue, lang=lang), "template"


def _group_turns_for_tts(
    turns: list[tuple[str, str]], max_chars: int = 900
) -> list[list[tuple[str, str]]]:
    groups: list[list[tuple[str, str]]] = []
    current: list[tuple[str, str]] = []
    cur_len = 0
    for spk, text in turns:
        if current and cur_len + len(text) > max_chars:
            groups.append(current)
            current = []
            cur_len = 0
        current.append((spk, text))
        cur_len += len(text)
    if current:
        groups.append(current)
    return groups


def _pcm_to_mp3(pcm_bytes: bytes, out_mp3: Path, sample_rate: int = 24000) -> float:
    """將 Gemini 回傳的 24kHz 16-bit mono PCM 轉檔為 96kbps MP3 並回傳實際秒數。"""
    duration = len(pcm_bytes) / float(sample_rate * 2)
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise RuntimeError("系統缺少 ffmpeg，無法將 Gemini PCM 轉為 MP3")

    with tempfile.TemporaryDirectory() as td:
        wav_path = Path(td) / "combined.wav"
        with wave.open(str(wav_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm_bytes)
        tmp_mp3 = out_mp3.with_name(f".{out_mp3.stem}.tmp.mp3")
        proc = subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-i",
                str(wav_path),
                "-af",
                "loudnorm=I=-16:TP=-1.5:LRA=11",
                "-codec:a",
                "libmp3lame",
                "-b:a",
                "96k",
                "-f",
                "mp3",
                str(tmp_mp3),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            tmp_mp3.unlink(missing_ok=True)
            raise RuntimeError(f"ffmpeg 轉檔失敗：{proc.stderr[-300:]}")
        os.replace(tmp_mp3, out_mp3)
    return duration


def _resolve_gemini_tts_models() -> tuple[str, ...]:
    """回傳 Gemini TTS 模型備援順序；若設定 GEMINI_TTS_MODEL 則置於最前且不重複。"""
    preferred_model = os.environ.get("GEMINI_TTS_MODEL", "").strip()
    if not preferred_model:
        return DEFAULT_GEMINI_TTS_MODELS
    return (preferred_model,) + tuple(
        m for m in DEFAULT_GEMINI_TTS_MODELS if m != preferred_model
    )


def _uses_structured_speech_metadata(model: str) -> bool:
    """Gemini 3.8+ TTS 將 text 視為逐字稿，須透過 speechMetadata 傳遞講者與風格。"""
    m = re.match(r"^gemini-(\d+)\.(\d+)", (model or "").strip())
    if not m:
        return False
    return (int(m.group(1)), int(m.group(2))) >= (3, 8)


def _build_gemini_tts_body(
    model: str,
    grp: list[tuple[str, str]],
    cfg: dict[str, Any],
    active_a: str,
    active_b: str,
) -> dict[str, Any]:
    """組裝 Gemini TTS generateContent 請求本體（相容 3.8 speechMetadata 與舊版純文字格式）。"""
    if _uses_structured_speech_metadata(model):
        style = str(cfg.get("tts_style_prompt") or "").strip().rstrip("：:").strip()
        parts: list[dict[str, Any]] = []
        for spk, txt in grp:
            metadata: dict[str, str] = {"speaker": spk}
            if style:
                metadata["style"] = style
            parts.append({"text": txt, "speechMetadata": metadata})
    else:
        dialogue_text = "\n".join(f"{spk}: {txt}" for spk, txt in grp)
        prompt = cfg["tts_style_prompt"] + "\n\n" + dialogue_text
        parts = [{"text": prompt}]

    return {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "multiSpeakerVoiceConfig": {
                    "speakerVoiceConfigs": [
                        {
                            "speaker": active_a,
                            "voiceConfig": {
                                "prebuiltVoiceConfig": {
                                    "voiceName": cfg["gemini_voice_a"]
                                }
                            },
                        },
                        {
                            "speaker": active_b,
                            "voiceConfig": {
                                "prebuiltVoiceConfig": {
                                    "voiceName": cfg["gemini_voice_b"]
                                }
                            },
                        },
                    ]
                }
            },
        },
    }


def _decode_gemini_audio_chunk(
    raw_bytes: bytes, mime_type: str, default_sample_rate: int = 24000
) -> tuple[bytes, int]:
    """解析 Gemini TTS 回傳的音訊區塊，同時相容 3.8 預設 WAV (RIFF) 與舊版無檔頭 PCM。"""
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WAVE":
        with wave.open(io.BytesIO(raw_bytes), "rb") as wf:
            rate = wf.getframerate() or default_sample_rate
            return wf.readframes(wf.getnframes()), rate
    sample_rate = default_sample_rate
    m_rate = re.search(r"rate=(\d+)", mime_type or "")
    if m_rate:
        sample_rate = int(m_rate.group(1))
    return raw_bytes, sample_rate


def _sanitize_error_detail(detail: str, api_key: str = "", limit: int = 200) -> str:
    """清理並截斷錯誤訊息至指定字數，絕不外洩 API 金鑰、URL key 參數或認證標頭。"""
    text = re.sub(r"\s+", " ", str(detail or "")).strip()
    if api_key:
        text = text.replace(api_key, "[REDACTED]")
    text = re.sub(
        r"([?&](?:api_)?key=)[^&\s\"'<>]+",
        r"\1[REDACTED]",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"(x-goog-api-key\s*[:=]\s*)[^\s,;\"'<>}]+",
        r"\1[REDACTED]",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(
        r"(authorization\s*[:=]\s*(?:bearer\s+)?)[^\s,;\"'<>}]+",
        r"\1[REDACTED]",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"AIza[0-9A-Za-z_\-]{10,}", "[REDACTED]", text)
    return text[:limit]


def _synthesize_gemini_tts(
    script: str, out_mp3: Path, lang: str = "zh-TW"
) -> tuple[str, float]:
    """透過 Gemini 原生多講者 TTS 合成高自然度雙人 Podcast。"""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("缺少 GEMINI_API_KEY，無法使用 Gemini 原生 TTS")

    cfg = get_lang_config(lang)
    turns = parse_dialogue_turns(script, lang=lang)
    if not turns:
        raise RuntimeError("腳本無有效對話輪次")
    seen_speakers: list[str] = []
    for spk, _ in turns:
        if spk not in seen_speakers:
            seen_speakers.append(spk)
    active_a = seen_speakers[0] if len(seen_speakers) >= 1 else cfg["speaker_a"]
    active_b = seen_speakers[1] if len(seen_speakers) >= 2 else cfg["speaker_b"]
    group_limit = 1600 if lang == "en" else 850
    groups = _group_turns_for_tts(turns, max_chars=group_limit)

    model_candidates = _resolve_gemini_tts_models()

    last_err = ""
    for model in model_candidates:
        url = GEMINI_ENDPOINT.format(model=model)
        pcm_all = bytearray()
        sample_rate = 24000
        ok = True
        for idx, grp in enumerate(groups):
            body = _build_gemini_tts_body(model, grp, cfg, active_a, active_b)
            try:
                resp = httpx.post(
                    url,
                    headers={
                        "Content-Type": "application/json",
                        "x-goog-api-key": api_key,
                    },
                    json=body,
                    timeout=180.0,
                )
            except Exception as exc:
                err_snippet = _sanitize_error_detail(str(exc), api_key=api_key, limit=200)
                last_err = f"{model} 連線錯誤：{type(exc).__name__}: {err_snippet}"
                ok = False
                break

            if resp.status_code != 200:
                err_snippet = _sanitize_error_detail(resp.text, api_key=api_key, limit=200)
                last_err = (
                    f"{model} HTTP {resp.status_code}: {err_snippet}"
                    if err_snippet
                    else f"{model} HTTP {resp.status_code}"
                )
                ok = False
                break

            try:
                data = resp.json()
                parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
            except Exception as exc:
                err_snippet = _sanitize_error_detail(str(exc), api_key=api_key, limit=200)
                last_err = f"{model} 回應 JSON 解析失敗：{err_snippet}"
                ok = False
                break

            inline = None
            for p in parts:
                if isinstance(p, dict) and isinstance(p.get("inlineData"), dict):
                    inline = p["inlineData"]
                    break
            if not inline or not inline.get("data"):
                last_err = f"{model} 未回傳音訊 inlineData"
                ok = False
                break

            mime = str(inline.get("mimeType") or "")
            try:
                raw_chunk = base64.b64decode(inline["data"])
                pcm_chunk, sample_rate = _decode_gemini_audio_chunk(
                    raw_chunk, mime, default_sample_rate=sample_rate
                )
            except Exception as exc:
                err_snippet = _sanitize_error_detail(str(exc), api_key=api_key, limit=200)
                last_err = f"{model} 音訊解碼失敗：{err_snippet}"
                ok = False
                break

            pcm_all.extend(pcm_chunk)
            if idx + 1 < len(groups):
                pcm_all.extend(b"\x00" * int(sample_rate * 2 * 0.32))

        if ok and pcm_all:
            duration = _pcm_to_mp3(bytes(pcm_all), out_mp3, sample_rate=sample_rate)
            return f"gemini-tts ({model})", duration

        print(f"提示：Gemini TTS ({lang}) 模型失敗，嘗試下一個備援：{last_err}")

    raise RuntimeError(f"Gemini 原生 TTS 全部模型失敗：{last_err}")


async def _synthesize_edge_dual_tts(
    script: str, out_mp3: Path, lang: str = "zh-TW"
) -> tuple[str, float]:
    """雙聲線交錯 edge-tts（自動備援，含自然換氣停頓與 ffmpeg 統一響度）。"""
    import edge_tts

    cfg = get_lang_config(lang)
    turns = parse_dialogue_turns(script, lang=lang)
    if not turns:
        raise RuntimeError("腳本無有效對話輪次")

    ffmpeg_bin = shutil.which("ffmpeg")
    with tempfile.TemporaryDirectory() as td:
        td_path = Path(td)
        seg_files: list[Path] = []
        raw_concat = bytearray()

        female_speakers = {cfg["speaker_a"], *(cfg.get("legacy_speakers") or ())[:1]}
        for idx, (speaker, text) in enumerate(turns):
            voice = cfg["edge_voice_a"] if speaker in female_speakers else cfg["edge_voice_b"]
            last_exc: Exception | None = None
            seg_bytes = bytearray()
            for attempt in range(3):
                try:
                    communicate = edge_tts.Communicate(text=text, voice=voice)
                    part = bytearray()
                    async for msg in communicate.stream():
                        if msg.get("type") == "audio":
                            part.extend(msg["data"])
                    if not part:
                        raise RuntimeError("edge-tts 未回傳音訊資料")
                    seg_bytes = part
                    last_exc = None
                    break
                except Exception as exc:
                    last_exc = exc
                    await asyncio.sleep(1.5 * (attempt + 1))
            if last_exc is not None:
                raise last_exc

            if ffmpeg_bin:
                seg_file = td_path / f"seg_{idx:03d}.mp3"
                seg_file.write_bytes(bytes(seg_bytes))
                seg_files.append(seg_file)
            else:
                raw_concat.extend(seg_bytes)

        tmp_mp3 = out_mp3.with_name(f".{out_mp3.stem}.tmp.mp3")
        if ffmpeg_bin and seg_files:
            silence_mp3 = td_path / "pause.mp3"
            subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "anullsrc=r=24000:cl=mono",
                    "-t",
                    "0.22",
                    "-q:a",
                    "9",
                    "-f",
                    "mp3",
                    str(silence_mp3),
                ],
                capture_output=True,
                check=False,
            )
            list_file = td_path / "list.txt"
            entries_txt: list[str] = []
            for idx, seg in enumerate(seg_files):
                entries_txt.append(f"file '{seg.as_posix()}'")
                if idx + 1 < len(seg_files) and silence_mp3.is_file():
                    entries_txt.append(f"file '{silence_mp3.as_posix()}'")
            list_file.write_text("\n".join(entries_txt) + "\n", encoding="utf-8")

            proc = subprocess.run(
                [
                    ffmpeg_bin,
                    "-y",
                    "-f",
                    "concat",
                    "-safe",
                    "0",
                    "-i",
                    str(list_file),
                    "-af",
                    "loudnorm=I=-16:TP=-1.5:LRA=11",
                    "-codec:a",
                    "libmp3lame",
                    "-b:a",
                    "96k",
                    "-f",
                    "mp3",
                    str(tmp_mp3),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode != 0:
                tmp_mp3.unlink(missing_ok=True)
                raise RuntimeError(f"ffmpeg 合併失敗：{proc.stderr[-300:]}")
            os.replace(tmp_mp3, out_mp3)
        else:
            tmp_mp3.write_bytes(bytes(raw_concat))
            os.replace(tmp_mp3, out_mp3)

    char_count = len(re.sub(r"\s+", "", script))
    return f"edge-tts-dual ({lang})", max(30.0, char_count / float(cfg["chars_per_sec"]))


def default_tts_synth(
    text: str, out_mp3: Path, tts_engine: str = "auto", lang: str = "zh-TW"
) -> tuple[str, float]:
    """合成雙人 Podcast MP3：auto 模式優先用 Gemini 原生真人感 TTS，失敗自動切換該語言雙聲線 edge-tts。"""
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    if tts_engine in {"auto", "gemini"}:
        try:
            return _synthesize_gemini_tts(text, out_mp3, lang=lang)
        except Exception as exc:
            if tts_engine == "gemini":
                raise
            print(f"提示：Gemini 原生 TTS ({lang}) 暫時無法使用，自動切換雙聲線 edge-tts（{exc}）")
    return asyncio.run(_synthesize_edge_dual_tts(text, out_mp3, lang=lang))


def _podcast_stem(issue_date: str, lang: str) -> str:
    cfg = get_lang_config(lang)
    return f"{issue_date}{cfg['suffix']}"


def prune_old_podcasts(podcast_dir: Path, keep_latest: int = 5) -> list[str]:
    """按語言分組，只保留每種語言最新 keep_latest 期 MP3 與 metadata。"""
    if not podcast_dir.exists() or keep_latest <= 0:
        return []
    buckets: dict[str, list[Path]] = {}
    for mp3 in podcast_files(podcast_dir):
        stem = mp3.stem
        lang_key = "zh-TW"
        for code, cfg in LANG_CONFIGS.items():
            suf = cfg["suffix"]
            if suf and stem.endswith(suf):
                lang_key = code
                break
        buckets.setdefault(lang_key, []).append(mp3)

    removed: list[str] = []
    for lang_files in buckets.values():
        lang_files.sort(reverse=True)
        for stale in lang_files[keep_latest:]:
            if stale.exists():
                stale.unlink()
                removed.append(stale.name)
            meta = stale.with_suffix(".json")
            if meta.exists():
                meta.unlink(missing_ok=True)
                removed.append(meta.name)
    return removed


class UploadError(RuntimeError):
    pass


def generate_podcast_for_issue(
    issue_json_path: Path,
    podcast_dir: Path,
    *,
    lang: str = "zh-TW",
    backend: str = "gemini",
    tts_engine: str = "auto",
    force: bool = False,
    keep_latest: int = 5,
    script_fn: Callable[..., tuple[str, str]] = generate_script,
    tts_fn: Callable[..., tuple[str, float]] = default_tts_synth,
    upload: Callable[[Path], str] | None = None,
) -> Path:
    """為單期日報 JSON 產出指定語言的雙人對談 MP3 與 metadata JSON。"""
    cfg = get_lang_config(lang)
    issue = json.loads(issue_json_path.read_text(encoding="utf-8"))
    issue_date = str(issue.get("date") or issue_json_path.stem).strip()
    # 跨日去重：載入昨日頭條主題，選題降權後續報導、標題避開昨日措辭
    prev_topics = load_previous_topics(
        issue_date, issue_json_path.parent, lang=lang, podcast_dir=podcast_dir
    )
    if prev_topics.get("phrases"):
        issue["_prev_topics"] = prev_topics
    # 開場跨日避重：載入前幾天同語言集數的開場白
    prev_openings = load_previous_openings(issue_date, podcast_dir, lang=lang)
    if prev_openings:
        issue["_prev_openings"] = prev_openings
    picked = select_podcast_entries(issue, lang=lang)
    podcast_dir.mkdir(parents=True, exist_ok=True)

    stem = _podcast_stem(issue_date, lang)
    mp3_path = podcast_dir / f"{stem}.mp3"
    meta_path = podcast_dir / f"{stem}.json"
    if meta_path.is_file():
        try:
            existing = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            existing = {}
        if not isinstance(existing, dict):
            existing = {}
        remote = existing.get("audio_url")
        # 轉換當日即使強制重跑，也保留已在網站上架的舊集。
        if upload and mp3_path.is_file() and not remote:
            return mp3_path
        if not force and (remote or mp3_path.is_file()) and not (
            existing.get("backend") == "template" and backend != "template"
        ):
            return mp3_path

    try:
        raw_script, used_backend = script_fn(issue, backend, lang)
    except TypeError:
        raw_script, used_backend = script_fn(issue, backend)

    if backend != "template" and used_backend == "template":
        raise RuntimeError(
            f"{backend} ({lang}) 腳本生成降級為 template，拒絕上架罐頭稿"
        )

    ai_title, script_body = extract_title_and_script(raw_script)
    script = script_body or raw_script
    seo_title = build_seo_episode_title(
        issue_date,
        picked,
        lang=lang,
        keywords=issue.get("keywords") if isinstance(issue.get("keywords"), list) else None,
        ai_title=ai_title,
        prev_topics=prev_topics if prev_topics.get("phrases") else None,
    )

    try:
        used_tts, duration_sec = tts_fn(script, mp3_path, tts_engine, lang)
    except TypeError:
        used_tts, duration_sec = tts_fn(script, mp3_path, tts_engine)

    char_count = len(re.sub(r"\s+", "", script))
    size_bytes = mp3_path.stat().st_size if mp3_path.is_file() else 0
    detected_speakers: list[str] = []
    for spk, _ in parse_dialogue_turns(script, lang=lang):
        if spk not in detected_speakers:
            detected_speakers.append(spk)
    meta_speakers = (
        detected_speakers[:2]
        if len(detected_speakers) >= 2
        else [cfg["speaker_a"], cfg["speaker_b"]]
    )
    meta = {
        "date": issue_date,
        "lang": lang,
        "lang_label": cfg["label"],
        "stem": stem,
        "title": seo_title,
        "voice": used_tts,
        "speakers": meta_speakers,
        "topic_count": len(picked),
        "picked_urls": [str(e.get("url") or "") for e in picked if e.get("url")],
        "backend": used_backend,
        "char_count": char_count,
        "duration_sec": max(30, int(round(duration_sec))),
        "bytes": size_bytes,
        "generated_at": datetime.now(TAIPEI_TZ).isoformat(),
        "script": script,
    }
    if upload:
        try:
            meta["audio_url"] = upload(mp3_path)
        except Exception as exc:
            raise UploadError(f"{mp3_path.name} 上傳失敗") from exc
    meta_path.write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    prune_old_podcasts(podcast_dir, keep_latest=keep_latest)
    return mp3_path


def _find_latest_issue_json(output_dir: Path) -> Path | None:
    return next(
        (path for path in sorted(output_dir.glob("*.json"), reverse=True)
         if read_digest(path) is not None),
        None,
    )



def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="產出每日動態長度多語系（中/日/韓/英）AI 通勤 Podcast MP3")
    parser.add_argument("--date", default=None, help="指定日報日期 YYYY-MM-DD（預設最新一期）")
    parser.add_argument("--output-dir", default="output", help="日報 JSON 目錄")
    parser.add_argument(
        "--langs",
        default="zh-TW",
        help="逗號分隔語言清單，例如 zh-TW,ja,ko,en（預設 zh-TW）",
    )
    parser.add_argument(
        "--backend",
        choices=("gemini", "agy", "template"),
        default="gemini",
        help="口語腳本生成後端（失敗自動降級為 template）",
    )
    parser.add_argument(
        "--tts",
        choices=("auto", "gemini", "edge"),
        default="auto",
        help="語音引擎（auto 優先使用 Gemini 原生真人感雙人 TTS，失敗自動降級為雙聲線 edge-tts）",
    )
    parser.add_argument("--release-repo", help="將新音檔上傳到指定 GitHub owner/repo")
    parser.add_argument("--force", action="store_true", help="即使當天 MP3 已存在也重新生成")
    parser.add_argument("--keep-latest", type=int, default=5, help="每種語言保留最新幾期 MP3")
    args = parser.parse_args(argv)
    langs = [token.strip() for token in args.langs.split(",") if token.strip()]
    if not langs:
        parser.error("--langs 至少需要一種語言")
    for lang in langs:
        try:
            get_lang_config(lang)
        except ValueError as exc:
            parser.error(str(exc))

    if args.date:
        try:
            if date.fromisoformat(args.date).isoformat() != args.date:
                raise ValueError
        except ValueError:
            parser.error("--date 必須是 YYYY-MM-DD")
    out_dir = Path(args.output_dir)
    issue_path = (
        out_dir / f"{args.date}.json"
        if args.date
        else _find_latest_issue_json(out_dir)
    )
    if issue_path is None or (args.date is not None and read_digest(issue_path) is None):
        print("找不到可生成 Podcast 的日報 JSON。")
        return 1

    def publish(path: Path) -> str:
        from cli.podcast_release import upload_episode

        with httpx.Client(
            headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"},
            timeout=120,
        ) as client:
            return upload_episode(path, args.release_repo, client)

    any_ok = False
    for lang in langs:
        try:
            mp3 = generate_podcast_for_issue(
                issue_path,
                out_dir / "podcast",
                lang=lang,
                backend=args.backend,
                tts_engine=args.tts,
                force=args.force,
                keep_latest=args.keep_latest,
                upload=publish if args.release_repo else None,
            )
            print(mp3)
            any_ok = True
        except UploadError as exc:
            print(f"{exc}：{exc.__cause__}")
            return 2
        except Exception as exc:
            print(f"警告：{lang} Podcast 產出失敗（{type(exc).__name__}: {exc}）")
    return 0 if any_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
