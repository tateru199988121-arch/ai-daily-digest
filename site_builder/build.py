"""靜態網站建置器：讀取日報 JSON，產出今日日報、快訊時間軸與歷史期數頁面。"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import html
import json
from pathlib import Path
import shutil
from typing import Any
from urllib.parse import quote, urlsplit

from core.score import importance

CATEGORIES: tuple[str, ...] = ("新模型", "開發工具", "研究", "產業", "應用")

CATEGORY_BADGE_CLASS: dict[str, str] = {
    "新模型": "badge-cat-model",
    "開發工具": "badge-cat-tools",
    "研究": "badge-cat-research",
    "產業": "badge-cat-industry",
    "應用": "badge-cat-app",
}

SOURCE_LABELS: dict[str, str] = {
    "openai": "OpenAI",
    "deepmind": "DeepMind",
    "google_ai": "Google AI",
    "microsoft_ai": "Microsoft AI",
    "ms_research": "Microsoft Research",
    "nvidia": "NVIDIA",
    "nvidia_dev": "NVIDIA Developer",
    "meta_eng_ml": "Meta ML",
    "aws_ml": "AWS ML",
    "huggingface": "Hugging Face",
    "mistral": "Mistral",
    "pytorch": "PyTorch",
    "bair": "Berkeley BAIR",
    "simon_willison": "Simon Willison",
    "techcrunch_ai": "TechCrunch AI",
    "theverge_ai": "The Verge AI",
    "mit_tr_ai": "MIT Tech Review",
    "wired_ai": "WIRED AI",
    "arstechnica_ai": "Ars Technica AI",
    "ithome_ai": "iThome AI",
    "technews_ai": "科技新報 AI",
    "inside_tw": "INSIDE",
    "jp_itmedia_ai": "ITmedia AI+ (JP)",
    "jp_publickey": "Publickey (JP)",
    "jp_gigazine": "GIGAZINE AI (JP)",
    "kr_aitimes": "AI Times (KR)",
    "kr_zdnet": "ZDNet Korea (KR)",
    "kr_geeknews": "GeekNews (KR)",
    "hn": "Hacker News",
    "hf_papers": "HF Daily Papers",
    "hf_models": "HF 熱門模型",
    "github_ai": "GitHub AI",
    "bluesky": "Bluesky AI",
    "x": "X 小道消息",
    "x_grok": "X / Grok 快報",
}

TAIPEI_TZ = timezone(timedelta(hours=8))
STATIC_DIR = Path(__file__).resolve().parent / "static"


def _esc(value: Any) -> str:
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def _safe_href(url: Any) -> str:
    raw = str(url or "").strip()
    if not raw:
        return "#"
    scheme = urlsplit(raw).scheme.lower()
    if scheme in {"http", "https"}:
        return _esc(raw)
    return "#"


def _safe_date_slug(raw_date: str) -> str:
    cleaned = raw_date.strip().replace("/", "-").replace("\\", "-")
    cleaned = cleaned.replace("..", "")
    return cleaned or "unknown"


def _format_source_label(raw_source: Any) -> str:
    source = str(raw_source or "").strip()
    if not source:
        return "未知來源"
    key = source.split(":", 1)[1] if ":" in source else source
    return SOURCE_LABELS.get(key, key)


def _category_badge_class(category: str) -> str:
    return CATEGORY_BADGE_CLASS.get(category, "badge-cat-other")


def _parse_iso_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _format_taipei_datetime(value: Any) -> str:
    dt = _parse_iso_datetime(value)
    if dt is None:
        return str(value or "").strip()
    return dt.astimezone(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M")


def _format_taipei_date(value: Any, fallback_date: str) -> str:
    dt = _parse_iso_datetime(value)
    if dt is None:
        return fallback_date
    return dt.astimezone(TAIPEI_TZ).strftime("%Y-%m-%d")


def _format_taipei_clock(value: Any) -> str:
    dt = _parse_iso_datetime(value)
    if dt is None:
        return "--:--"
    return dt.astimezone(TAIPEI_TZ).strftime("%H:%M")


def _parse_score(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    try:
        return int(str(value).strip())
    except ValueError:
        return 0


def _load_issues(output_dir: Path) -> list[dict[str, Any]]:
    if not output_dir.exists():
        return []
    issues: list[dict[str, Any]] = []
    for json_path in sorted(output_dir.glob("*.json")):
        if json_path.name == "feed.json":
            continue
        raw_text = json_path.read_text(encoding="utf-8")
        data = json.loads(raw_text)
        if not isinstance(data, dict):
            continue
        issue_date = str(data.get("date") or json_path.stem).strip()
        raw_entries = data.get("entries") if isinstance(data.get("entries"), list) else []
        entries = sorted(
            (e for e in raw_entries if isinstance(e, dict)),
            key=lambda e: importance(e.get("score")),
            reverse=True,
        )
        issue = {
            "date": issue_date,
            "slug": _safe_date_slug(issue_date),
            "generated_at": str(data.get("generated_at") or "").strip(),
            "entries": entries,
            "top_urls": data.get("top_urls") if isinstance(data.get("top_urls"), list) else [],
            "keywords": data.get("keywords") if isinstance(data.get("keywords"), list) else [],
            "learn": data.get("learn") if isinstance(data.get("learn"), dict) else None,
            "sources": data.get("sources") if isinstance(data.get("sources"), dict) else {},
        }
        issues.append(issue)
    issues.sort(key=lambda item: item["date"], reverse=True)
    return issues


PODCAST_LANG_ORDER: tuple[str, ...] = ("zh-TW", "ja", "ko", "en")
PODCAST_LANG_LABELS: dict[str, str] = {
    "zh-TW": "🇹🇼 中文",
    "ja": "🇯🇵 日本語",
    "ko": "🇰🇷 한국어",
    "en": "🇺🇸 English",
}


def _detect_podcast_date_and_lang(stem: str) -> tuple[str, str]:
    for suffix, code in (("-ja", "ja"), ("-ko", "ko"), ("-en", "en")):
        if stem.endswith(suffix):
            return _safe_date_slug(stem[: -len(suffix)]), code
    return _safe_date_slug(stem), "zh-TW"


def _load_podcasts(output_dir: Path) -> dict[str, list[dict[str, Any]]]:
    podcast_dir = output_dir / "podcast"
    if not podcast_dir.is_dir():
        return {}
    by_date: dict[str, list[dict[str, Any]]] = {}
    for mp3_path in sorted(podcast_dir.glob("*.mp3")):
        if mp3_path.name.startswith("."):
            continue
        date_slug, detected_lang = _detect_podcast_date_and_lang(mp3_path.stem)
        meta_path = mp3_path.with_suffix(".json")
        meta: dict[str, Any] = {}
        if meta_path.is_file():
            try:
                loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    meta = loaded
            except (ValueError, OSError):
                meta = {}
        lang = str(meta.get("lang") or detected_lang)
        file_stem = _safe_date_slug(mp3_path.stem)
        by_date.setdefault(date_slug, []).append(
            {
                "date": str(meta.get("date") or date_slug),
                "slug": date_slug,
                "file_stem": file_stem,
                "lang": lang,
                "lang_label": str(
                    meta.get("lang_label") or PODCAST_LANG_LABELS.get(lang, lang)
                ),
                "mp3_path": mp3_path,
                "title": str(meta.get("title") or f"AI 每日日報雙人早報 {date_slug}"),
                "voice": str(meta.get("voice") or "dual"),
                "speakers": meta.get("speakers")
                if isinstance(meta.get("speakers"), list)
                else ["小晴", "阿凱"],
                "topic_count": _parse_score(meta.get("topic_count")),
                "duration_sec": _parse_score(meta.get("duration_sec")) or 180,
                "script": str(meta.get("script") or "").strip(),
            }
        )
    order_map = {code: idx for idx, code in enumerate(PODCAST_LANG_ORDER)}
    for items in by_date.values():
        items.sort(key=lambda p: order_map.get(p["lang"], 99))
    return by_date


def _format_duration_label(seconds: int) -> str:
    sec = max(0, int(seconds))
    mins, rem = divmod(sec, 60)
    return f"{mins}:{rem:02d}"


def _format_voice_meta(pod: dict[str, Any]) -> str:
    duration_label = _format_duration_label(pod["duration_sec"])
    voice_raw = str(pod.get("voice") or "")
    if "gemini-tts" in voice_raw:
        voice_label = "雙人真人感對談（Gemini Audio）"
    elif "dual" in voice_raw:
        voice_label = "男女雙人對談"
    elif "YunJhe" in voice_raw:
        voice_label = "台灣男聲"
    else:
        voice_label = "台灣女聲"
    topic_count = int(pod.get("topic_count") or 0)
    topic_part = f" · 精選 {topic_count} 則重點" if topic_count > 0 else ""
    return f"{voice_label}{topic_part} · 約 {duration_label}"


def _render_transcript_paragraphs(pod: dict[str, Any]) -> str:
    script_text = pod.get("script") or ""
    if not script_text:
        return ""
    speakers = pod.get("speakers") or ["小晴", "阿凱"]
    spk_a = str(speakers[0]) if len(speakers) > 0 else "小晴"
    spk_b = str(speakers[1]) if len(speakers) > 1 else "阿凱"
    paras: list[str] = []
    for raw_line in script_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith(f"{spk_a}：") or line.startswith(f"{spk_a}:"):
            body = line[len(spk_a) + 1 :].strip()
            paras.append(f'<p><strong class="spk-a">{_esc(spk_a)}</strong>：{_esc(body)}</p>')
        elif line.startswith(f"{spk_b}：") or line.startswith(f"{spk_b}:"):
            body = line[len(spk_b) + 1 :].strip()
            paras.append(f'<p><strong class="spk-b">{_esc(spk_b)}</strong>：{_esc(body)}</p>')
        else:
            paras.append(f"<p>{_esc(line)}</p>")
    return "".join(paras)


PODCAST_PLATFORM_LINKS: dict[str, dict[str, str]] = {
    "zh-TW": {
        "spotify": "https://open.spotify.com/show/3vPeNPZL1DPqoxuaNOhAq9",
        "apple": "https://podcasts.apple.com/podcast/id6845448336",
        "pocket_casts": "https://pca.st/65v4aou9",
        "rss": "podcast.xml",
    },
    "ja": {
        "spotify": "https://open.spotify.com/show/4nj9H27TEg6J7uYamAebCq",
        "apple": "https://podcasts.apple.com/podcast/id6845451182",
        "pocket_casts": "https://pca.st/4083oasm",
        "rss": "podcast-ja.xml",
    },
    "ko": {
        "spotify": "https://open.spotify.com/show/19Jkx6hXA3RGfncuAYrW8Z",
        "apple": "https://podcasts.apple.com/podcast/id6845451775",
        "pocket_casts": "https://pca.st/hu98pf7g",
        "rss": "podcast-ko.xml",
    },
    "en": {
        "spotify": "https://open.spotify.com/show/2zkmV9pxyEPgr4Mcg6KsT1",
        "apple": "https://podcasts.apple.com/podcast/id6845451821",
        "pocket_casts": "https://pca.st/4prjchlk",
        "rss": "podcast-en.xml",
    },
}


def _render_podcast_player(
    podcasts: list[dict[str, Any]] | None, *, asset_prefix: str
) -> str:
    if not podcasts:
        return ""
    primary = podcasts[0]
    audio_href = f'{asset_prefix}audio/{primary["file_stem"]}.mp3'
    title = _esc(primary["title"])
    duration_label = _format_duration_label(primary["duration_sec"])
    meta_label = _format_voice_meta(primary)
    primary_links = PODCAST_PLATFORM_LINKS.get(
        primary["lang"], PODCAST_PLATFORM_LINKS["zh-TW"]
    )
    primary_rss = f'{asset_prefix}{primary_links["rss"]}'

    lang_tabs_html = ""
    if len(podcasts) > 1:
        tab_btns: list[str] = []
        for idx, pod in enumerate(podcasts):
            p_audio = f'{asset_prefix}audio/{pod["file_stem"]}.mp3'
            p_dur = _format_duration_label(pod["duration_sec"])
            p_meta = _format_voice_meta(pod)
            p_links = PODCAST_PLATFORM_LINKS.get(
                pod["lang"], PODCAST_PLATFORM_LINKS["zh-TW"]
            )
            p_rss = f'{asset_prefix}{p_links["rss"]}'
            active_cls = " is-active" if idx == 0 else ""
            tab_btns.append(
                f'<button type="button" class="pod-lang-btn{active_cls}" '
                f'data-pod-lang="{_esc(pod["lang"])}" '
                f'data-pod-src="{_esc(p_audio)}" '
                f'data-pod-title="{_esc(pod["title"])}" '
                f'data-pod-meta="{_esc(p_meta)}" '
                f'data-pod-dur="{_esc(p_dur)}" '
                f'data-pod-spotify="{_esc(p_links["spotify"])}" '
                f'data-pod-apple="{_esc(p_links["apple"])}" '
                f'data-pod-pocket="{_esc(p_links["pocket_casts"])}" '
                f'data-pod-rss="{_esc(p_rss)}">'
                f'{_esc(pod["lang_label"])}</button>'
            )
        lang_tabs_html = (
            '      <div class="podcast-lang-bar" role="tablist" aria-label="切換 Podcast 語言">\n'
            f'        {"".join(tab_btns)}\n'
            "      </div>\n"
        )

    platforms_html = (
        '      <div class="podcast-platforms" aria-label="在 Podcast 平台收聽">\n'
        '        <span class="podcast-platforms-label">在外部平台收聽</span>\n'
        f'        <a class="pod-plat-btn pod-plat-spotify" data-pod-link-spotify href="{_esc(primary_links["spotify"])}" target="_blank" rel="noopener noreferrer">'
        '<span class="pod-plat-dot" aria-hidden="true"></span>Spotify</a>\n'
        f'        <a class="pod-plat-btn pod-plat-apple" data-pod-link-apple href="{_esc(primary_links["apple"])}" target="_blank" rel="noopener noreferrer">'
        '<span class="pod-plat-dot" aria-hidden="true"></span>Apple Podcasts</a>\n'
        f'        <a class="pod-plat-btn pod-plat-pocket" data-pod-link-pocket href="{_esc(primary_links["pocket_casts"])}" target="_blank" rel="noopener noreferrer">'
        '<span class="pod-plat-dot" aria-hidden="true"></span>Pocket Casts</a>\n'
        f'        <a class="pod-plat-btn pod-plat-rss" data-pod-link-rss href="{_esc(primary_rss)}" target="_blank" rel="noopener noreferrer">'
        '<span class="pod-plat-dot" aria-hidden="true"></span>RSS</a>\n'
        '        <a class="pod-plat-btn pod-plat-feedback" href="mailto:aipodcast19991231@gmail.com?subject=AI%20Daily%20Digest%20Feedback">'
        '<span class="pod-plat-dot" aria-hidden="true"></span>✉️ Feedback / 合作信箱</a>\n'
        "      </div>\n"
    )

    transcript_panels: list[str] = []
    for idx, pod in enumerate(podcasts):
        body_html = _render_transcript_paragraphs(pod)
        if not body_html:
            continue
        hidden_cls = "" if idx == 0 else " is-hidden"
        transcript_panels.append(
            f'<div class="podcast-transcript-body{hidden_cls}" data-pod-transcript="{_esc(pod["lang"])}">{body_html}</div>'
        )
    transcript_html = ""
    if transcript_panels:
        transcript_html = (
            '      <details class="podcast-transcript">\n'
            '        <summary>📄 展開今日對談逐字稿</summary>\n'
            f'        {"".join(transcript_panels)}\n'
            "      </details>\n"
        )

    return (
        '    <section class="podcast-card" data-glow-card data-podcast-player aria-label="每日通勤 AI Podcast 播放器">\n'
        '      <div class="podcast-top">\n'
        '        <div class="podcast-head-left">\n'
        '          <span class="podcast-badge">🎧 通勤 AI PODCAST</span>\n'
        f'          <span class="podcast-meta-chip" data-pod-meta-label>{_esc(meta_label)}</span>\n'
        "        </div>\n"
        '        <div class="podcast-eq" aria-hidden="true">'
        "<span></span><span></span><span></span><span></span><span></span>"
        "</div>\n"
        "      </div>\n"
        f"{lang_tabs_html}"
        f'      <h2 class="podcast-title" data-pod-title-el>{title}</h2>\n'
        '      <p class="podcast-desc">依當天重要新聞量動態調整長度，一男一女自然聊完今天最關鍵的 AI 動態與延伸觀點（支援多語切換）。</p>\n'
        '      <div class="podcast-controls">\n'
        '        <button type="button" class="podcast-play-btn" data-pod-play aria-label="播放或暫停">▶</button>\n'
        '        <div class="podcast-progress-wrap">\n'
        '          <input type="range" class="podcast-seek" data-pod-seek min="0" max="100" value="0" step="0.1" aria-label="播放進度">\n'
        '          <div class="podcast-time-row">\n'
        '            <span data-pod-current>0:00</span>\n'
        f'            <span data-pod-duration>{_esc(duration_label)}</span>\n'
        "          </div>\n"
        "        </div>\n"
        '        <div class="podcast-extra-btns">\n'
        '          <button type="button" class="btn btn-sm" data-pod-skip="-15" title="倒轉 15 秒">-15s</button>\n'
        '          <button type="button" class="btn btn-sm" data-pod-skip="15" title="快轉 15 秒">+15s</button>\n'
        '          <button type="button" class="btn btn-sm" data-pod-speed title="切換播放倍速">1.0x</button>\n'
        f'          <a class="btn btn-sm" data-pod-download href="{_esc(audio_href)}" download>⬇ MP3</a>\n'
        "        </div>\n"
        "      </div>\n"
        f"{platforms_html}"
        f'      <audio preload="metadata" data-pod-audio src="{_esc(audio_href)}"></audio>\n'
        f"{transcript_html}"
        "    </section>\n"
    )


def _load_feed(output_dir: Path) -> dict[str, Any] | None:
    feed_path = output_dir / "feed" / "feed.json"
    if not feed_path.is_file():
        return None
    data = json.loads(feed_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return None
    return {
        "updated_at": str(data.get("updated_at") or "").strip(),
        "entries": data.get("entries") if isinstance(data.get("entries"), list) else [],
        "sources": data.get("sources") if isinstance(data.get("sources"), dict) else {},
    }


def _split_top_and_other(
    entries: list[dict[str, Any]], top_urls: list[str]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not entries:
        return [], []
    top_entries: list[dict[str, Any]] = []
    used_indices: set[int] = set()
    has_scored = any(importance(e.get("score")) > 0 for e in entries)
    target_top = min(3, len(top_urls)) if top_urls else 3

    if top_urls:
        for url in top_urls:
            if len(top_entries) >= target_top:
                break
            for idx, entry in enumerate(entries):
                if idx in used_indices:
                    continue
                if str(entry.get("url") or "") == str(url):
                    if has_scored and importance(entry.get("score")) == 0:
                        continue
                    top_entries.append(entry)
                    used_indices.add(idx)
                    break

    if len(top_entries) < target_top:
        ranked_indices = sorted(
            (idx for idx in range(len(entries)) if idx not in used_indices),
            key=lambda idx: importance(entries[idx].get("score")),
            reverse=True,
        )
        for idx in ranked_indices:
            if len(top_entries) >= target_top:
                break
            top_entries.append(entries[idx])
            used_indices.add(idx)

    top_entries.sort(key=lambda e: importance(e.get("score")), reverse=True)
    other_entries = [
        entry for idx, entry in enumerate(entries) if idx not in used_indices
    ]
    return top_entries, other_entries


def _group_by_category(
    entries: list[dict[str, Any]],
) -> list[tuple[str, list[dict[str, Any]]]]:
    buckets: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        category = str(entry.get("category") or "產業").strip() or "產業"
        buckets.setdefault(category, []).append(entry)

    ordered: list[tuple[str, list[dict[str, Any]]]] = []
    for cat in CATEGORIES:
        if cat in buckets:
            ordered.append((cat, buckets[cat]))
    for cat, cat_entries in buckets.items():
        if cat not in CATEGORIES:
            ordered.append((cat, cat_entries))
    return ordered


def _render_toast() -> str:
    return '  <div id="site-toast" class="site-toast" role="status" aria-live="polite"></div>\n'


def _render_layout(
    *,
    page_title: str,
    active_nav: str,
    asset_prefix: str,
    main_html: str,
    footer_extra_html: str = "",
    page_description: str = "完全免費、每 30 分鐘自動更新的全球 AI 即時快訊與每日 07:00 中文精選日報，涵蓋官方部落格、論文、開源專案與科技媒體。",
) -> str:
    index_href = f"{asset_prefix}index.html"
    feed_href = f"{asset_prefix}feed.html"
    archive_href = f"{asset_prefix}archive.html"
    css_href = f"{asset_prefix}assets/style.css"
    js_href = f"{asset_prefix}assets/app.js"

    nav_items = [
        ("daily", "首頁", index_href),
        ("feed", "即時快訊", feed_href),
        ("archive", "歷史日報", archive_href),
    ]
    nav_links = []
    for key, label, href in nav_items:
        cls = "nav-link is-active" if key == active_nav else "nav-link"
        aria = ' aria-current="page"' if key == active_nav else ""
        nav_links.append(f'<a class="{cls}" href="{_esc(href)}"{aria}>{_esc(label)}</a>')

    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-Hant">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'  <meta name="description" content="{_esc(page_description)}">\n'
        f'  <meta property="og:title" content="{_esc(page_title)}">\n'
        f'  <meta property="og:description" content="{_esc(page_description)}">\n'
        '  <meta property="og:type" content="website">\n'
        f"  <title>{_esc(page_title)}</title>\n"
        f'  <link rel="stylesheet" href="{_esc(css_href)}">\n'
        f'  <script src="{_esc(js_href)}" defer></script>\n'
        "</head>\n"
        "<body>\n"
        '  <div class="fx-layer" aria-hidden="true">\n'
        '    <div class="fx-grid"></div>\n'
        '    <div class="fx-aurora"></div>\n'
        '    <div class="fx-spotlight"></div>\n'
        '    <canvas id="fx-canvas" class="fx-canvas"></canvas>\n'
        "  </div>\n"
        '  <header class="site-header">\n'
        '    <div class="container header-inner">\n'
        f'      <a class="brand" href="{_esc(index_href)}">'
        '<span class="brand-dot" aria-hidden="true"></span>'
        '<span class="brand-text">AI 每日日報</span>'
        '<span class="brand-ver">FREE</span></a>\n'
        '      <div class="header-right">\n'
        '        <nav class="site-nav" aria-label="主導覽">\n'
        f'          {"".join(nav_links)}\n'
        "        </nav>\n"
        '        <div class="header-actions">\n'
        '          <button type="button" id="fx-toggle" class="btn-icon" aria-label="切換滑鼠光場特效" title="滑鼠光場特效：開啟">✨</button>\n'
        '          <button type="button" id="theme-toggle" class="btn-icon" aria-label="切換深淺主題" title="切換主題模式">🌌</button>\n'
        "        </div>\n"
        "      </div>\n"
        "    </div>\n"
        "  </header>\n"
        '  <main class="container page-main">\n'
        f"{main_html}\n"
        "  </main>\n"
        '  <footer class="site-footer">\n'
        '    <div class="container">\n'
        f"{footer_extra_html}"
        '      <div class="footer-note">\n'
        "        <span>AI 每日日報 · AI 全自動抓取新聞與生成 · 每 30 分鐘自動更新</span>\n"
        '        <span>意見回饋（Feedback）／廣告置入合作：<a href="mailto:aipodcast19991231@gmail.com?subject=AI%20Daily%20Digest%20Feedback">aipodcast19991231@gmail.com</a></span>\n'
        "      </div>\n"
        "    </div>\n"
        "  </footer>\n"
        f"{_render_toast()}"
        "</body>\n"
        "</html>\n"
    )


def _render_sources_footer(sources: dict[str, Any], generated_at: str) -> str:
    if not sources and not generated_at:
        return ""
    total_sources = len(sources)
    ok_sources = 0
    err_sources = 0
    total_count = 0
    pills: list[str] = []

    for name, info in sources.items():
        if isinstance(info, dict):
            count = _parse_score(info.get("count"))
            error = info.get("error")
        else:
            count = 0
            error = None
        total_count += count
        label = _format_source_label(name)
        if error:
            err_sources += 1
            err_text = str(error)
            if len(err_text) > 80:
                err_text = err_text[:77] + "..."
            pills.append(
                f'<span class="source-pill is-error">'
                f"{_esc(label)} · 失敗（{_esc(err_text)}）</span>"
            )
        else:
            ok_sources += 1
            pills.append(
                f'<span class="source-pill">'
                f"{_esc(label)} · {count} 則</span>"
            )

    summary_parts = []
    if total_sources:
        summary_parts.append(
            f"資料來源：共 {total_sources} 個來源（正常 {ok_sources}、異常 {err_sources}，抓取 {total_count} 則）"
        )
    if generated_at:
        summary_parts.append(f"更新時間：{_format_taipei_datetime(generated_at)}（台灣時間）")

    pills_html = (
        f'<div class="sources-grid">{"".join(pills)}</div>' if pills else ""
    )
    return (
        '      <section class="sources-box" aria-label="資料來源狀態">\n'
        f'        <div class="sources-summary">{_esc(" · ".join(summary_parts))}</div>\n'
        f"        {pills_html}\n"
        "      </section>\n"
    )


def _render_keywords_chips(
    keywords: list[Any], *, feed_href: str, mini: bool = False
) -> str:
    chips: list[str] = []
    for kw in keywords:
        text = str(kw or "").strip()
        if not text:
            continue
        if mini:
            chips.append(f'<span class="kw-chip kw-chip-mini">#{_esc(text)}</span>')
        else:
            link = f"{feed_href}?kw={quote(text)}"
            chips.append(
                f'<a class="kw-chip kw-chip-link" href="{_esc(link)}">#{_esc(text)}</a>'
            )
    if not chips:
        return ""
    return f'<div class="kw-list">{"".join(chips)}</div>'


def _render_related_links(entry: dict[str, Any]) -> str:
    raw_related = entry.get("related")
    if not isinstance(raw_related, list):
        return ""
    links: list[str] = []
    for item in raw_related:
        if not isinstance(item, dict):
            continue
        raw_url = str(item.get("url") or "").strip()
        if not raw_url:
            continue
        href = _safe_href(raw_url)
        label = _esc(_format_source_label(item.get("source")))
        links.append(
            f'<a class="related-link" href="{href}" target="_blank" rel="noopener">{label}</a>'
        )
    if not links:
        return ""
    return (
        '<div class="related-links">'
        '<span class="related-label">另見：</span>'
        + "、".join(links)
        + "</div>"
    )


def _render_item_actions(raw_url: str, href: str) -> str:
    return (
        '<div class="item-actions">'
        f'<button type="button" class="action-btn" data-bookmark-url="{_esc(raw_url)}" aria-pressed="false" title="收藏此消息">☆ 收藏</button>'
        f'<button type="button" class="action-btn" data-copy-url="{_esc(raw_url)}" title="複製原文連結">複製</button>'
        f'<a class="origin-link" href="{href}" target="_blank" rel="noopener">原文 ↗</a>'
        "</div>"
    )


def _render_top_cards(entries: list[dict[str, Any]]) -> str:
    if not entries:
        return '<div class="empty-state">本期尚無重點消息。</div>'

    cards: list[str] = []
    for idx, entry in enumerate(entries, start=1):
        title = _esc(entry.get("title") or "（無標題）")
        summary = _esc(entry.get("summary") or "")
        raw_url = str(entry.get("url") or "").strip()
        href = _safe_href(raw_url)
        category = str(entry.get("category") or "產業")
        cat_cls = _category_badge_class(category)
        source_label = _esc(_format_source_label(entry.get("source")))
        score = importance(entry.get("score"))
        score_cls = "score-pill is-high" if score >= 8 else "score-pill"
        score_html = f'<span class="{score_cls}">重要度 {score}/10</span>' if score > 0 else ""
        related_html = _render_related_links(entry)
        related_line = f"        {related_html}\n" if related_html else ""

        cards.append(
            '      <article class="top-card" data-glow-card data-tilt-card>\n'
            '        <div class="top-card-head">\n'
            f'          <span class="rank-num">0{idx}</span>\n'
            f'          <span class="badge {cat_cls}">{_esc(category)}</span>\n'
            f"          {score_html}\n"
            "        </div>\n"
            f'        <h3 class="card-title"><a href="{href}" target="_blank" rel="noopener">{title}</a></h3>\n'
            f'        <p class="card-summary">{summary}</p>\n'
            f"{related_line}"
            '        <div class="card-foot">\n'
            f'          <span class="source-tag">{source_label}</span>\n'
            f'          {_render_item_actions(raw_url, href)}\n'
            "        </div>\n"
            "      </article>"
        )
    return '<div class="top-grid">\n' + "\n".join(cards) + "\n    </div>"


def _render_other_categories(entries: list[dict[str, Any]]) -> str:
    grouped = _group_by_category(entries)
    if not grouped:
        return '<div class="empty-state">本期其餘消息皆已收錄於上方今日三大重點。</div>'

    jump_pills: list[str] = []
    blocks: list[str] = []
    for idx, (category, cat_entries) in enumerate(grouped):
        cat_cls = _category_badge_class(category)
        anchor_id = f"cat-group-{idx}"
        jump_pills.append(
            f'<a class="jump-pill" href="#{anchor_id}">{_esc(category)} <span>{len(cat_entries)}</span></a>'
        )
        items_html: list[str] = []
        for entry in cat_entries:
            title = _esc(entry.get("title") or "（無標題）")
            summary = _esc(entry.get("summary") or "")
            raw_url = str(entry.get("url") or "").strip()
            href = _safe_href(raw_url)
            source_label = _esc(_format_source_label(entry.get("source")))
            published_raw = str(entry.get("published_at") or "").strip()
            published_label = _format_taipei_datetime(published_raw)
            time_html = ""
            if published_raw:
                time_html = (
                    f'<time datetime="{_esc(published_raw)}" '
                    f'data-published-at="{_esc(published_raw)}" '
                    f'title="{_esc(published_label)}">{_esc(published_label)}</time>'
                )
            score = importance(entry.get("score"))
            score_html = f'<span class="score-pill">{score}/10</span>' if score > 0 else ""
            entry_kws = entry.get("keywords") if isinstance(entry.get("keywords"), list) else []
            kws_html = _render_keywords_chips(entry_kws, feed_href="", mini=True)
            related_html = _render_related_links(entry)
            related_line = f"          {related_html}\n" if related_html else ""

            items_html.append(
                '        <article class="news-item">\n'
                '          <div class="news-meta">\n'
                f'            <span class="source-tag">{source_label}</span>\n'
                f"            {time_html}\n"
                f"            {score_html}\n"
                "          </div>\n"
                f'          <h4 class="news-title"><a href="{href}" target="_blank" rel="noopener">{title}</a></h4>\n'
                f'          <p class="news-summary">{summary}</p>\n'
                f"{related_line}"
                '          <div class="news-foot">\n'
                f"            <div>{kws_html}</div>\n"
                f"            {_render_item_actions(raw_url, href)}\n"
                "          </div>\n"
                "        </article>"
            )

        blocks.append(
            f'      <div id="{anchor_id}" class="category-block">\n'
            '        <h3 class="category-heading">\n'
            f'          <span class="badge {cat_cls}">{_esc(category)}</span>\n'
            f'          <span class="category-count">{len(cat_entries)} 則</span>\n'
            "        </h3>\n"
            '        <div class="news-list">\n'
            + "\n".join(items_html)
            + "\n        </div>\n"
            "      </div>"
        )
    toc_html = (
        '      <nav class="category-toc" aria-label="分類快速跳轉">\n'
        f'        {"".join(jump_pills)}\n'
        "      </nav>\n"
        if len(jump_pills) > 1
        else ""
    )
    return toc_html + "\n".join(blocks)


def _render_daily_issue(
    issue: dict[str, Any],
    *,
    asset_prefix: str,
    active_nav: str,
    newer_issue: dict[str, Any] | None = None,
    older_issue: dict[str, Any] | None = None,
    podcast: dict[str, Any] | None = None,
) -> str:
    issue_date = issue["date"]
    title = f"AI 每日日報 {issue_date}"
    entries = issue["entries"]
    top_entries, other_entries = _split_top_and_other(entries, issue["top_urls"])
    feed_href = f"{asset_prefix}feed.html"

    generated_label = _format_taipei_datetime(issue["generated_at"])
    meta_parts = [f'<span class="hero-meta-item">共 {len(entries)} 則精選</span>']
    if generated_label:
        meta_parts.append(
            f'<span class="hero-meta-item">更新於 {_esc(generated_label)}</span>'
        )
    meta_parts.append(
        f'<a class="hero-meta-item" href="{_esc(feed_href)}">查看即時快訊 →</a>'
    )

    pager_html = ""
    if newer_issue is not None or older_issue is not None:
        older_link = (
            f'<a href="{_esc(older_issue["slug"])}.html">← 上一期（{_esc(older_issue["date"])}）</a>'
            if older_issue
            else "<span></span>"
        )
        newer_link = (
            f'<a href="{_esc(newer_issue["slug"])}.html">下一期（{_esc(newer_issue["date"])}） →</a>'
            if newer_issue
            else "<span></span>"
        )
        pager_html = (
            '      <div class="issue-pager">\n'
            f"        {older_link}\n"
            f"        {newer_link}\n"
            "      </div>\n"
        )

    keywords_html = _render_keywords_chips(issue["keywords"], feed_href=feed_href)
    if not keywords_html:
        keywords_html = '<p class="card-summary">今天沒有明顯上升的關鍵字。</p>'

    learn = issue["learn"]
    if learn:
        learn_title = _esc(learn.get("title") or "（無標題）")
        learn_summary = _esc(learn.get("summary") or "")
        learn_href = _safe_href(learn.get("url"))
        learn_cat = str(learn.get("category") or "應用")
        learn_cat_cls = _category_badge_class(learn_cat)
        learn_body = (
            f'<span class="badge {learn_cat_cls}">{_esc(learn_cat)}</span>\n'
            f'        <h3 class="learn-title"><a href="{learn_href}" target="_blank" rel="noopener">{learn_title}</a></h3>\n'
            f'        <p class="learn-summary">{learn_summary}</p>\n'
            f'        <a class="origin-link" href="{learn_href}" target="_blank" rel="noopener">前往原文 ↗</a>'
        )
    else:
        learn_body = '<p class="learn-summary">今天沒有推薦。</p>'

    high_score_count = sum(1 for e in entries if importance(e.get("score")) >= 8)
    ok_sources_count = sum(
        1
        for info in issue["sources"].values()
        if isinstance(info, dict) and not info.get("error")
    )
    source_stat_value = (
        f"{ok_sources_count}/{len(issue['sources'])}"
        if issue["sources"]
        else str(len({str(e.get("source") or "") for e in entries if e.get("source")}))
    )

    stats_html = (
        '      <div class="stats-bar" aria-label="本期統計">\n'
        '        <div class="stat-item"><span class="stat-value">'
        f"{len(entries)}"
        '</span><span class="stat-label">精選 AI 消息</span></div>\n'
        '        <div class="stat-item"><span class="stat-value">'
        f"{_esc(source_stat_value)}"
        '</span><span class="stat-label">活躍資訊來源</span></div>\n'
        '        <div class="stat-item"><span class="stat-value">'
        f"{high_score_count}"
        '</span><span class="stat-label">重點快報（≥8分）</span></div>\n'
        '        <div class="stat-item"><span class="stat-value">'
        f'{len(issue["keywords"])}'
        '</span><span class="stat-label">上升關鍵字</span></div>\n'
        "      </div>\n"
    )

    main_html = (
        '    <section class="hero hero-futuristic" data-glow-card>\n'
        '      <div class="hero-scanline" aria-hidden="true"></div>\n'
        '      <span class="hud-corner hud-tl" aria-hidden="true"></span>\n'
        '      <span class="hud-corner hud-tr" aria-hidden="true"></span>\n'
        '      <span class="hud-corner hud-bl" aria-hidden="true"></span>\n'
        '      <span class="hud-corner hud-br" aria-hidden="true"></span>\n'
        '      <div class="hero-top-row">\n'
        f'        <div class="hero-kicker"><span class="live-dot" aria-hidden="true"></span>NEURAL AI BRIEFING · {_esc(issue_date)}</div>\n'
        '        <div class="hero-actions">\n'
        f'          <a class="btn btn-sm hero-ghost-btn" href="{_esc(feed_href)}">⚡ 進入即時快訊</a>\n'
        "        </div>\n"
        "      </div>\n"
        f'      <h1 class="hero-title">{_esc(title)}</h1>\n'
        '      <p class="hero-lead">即時聚合全球 AI 官方實驗室、開源模型、GitHub 趨勢與權威科技媒體，為你過濾雜訊、直擊每天最值得關注的突破。</p>\n'
        f'      <div class="hero-meta">{"".join(meta_parts)}</div>\n'
        f"{stats_html}"
        f"{pager_html}"
        "    </section>\n"
        "\n"
        f"{_render_podcast_player(podcast, asset_prefix=asset_prefix)}"
        '    <section class="section" aria-labelledby="top-heading">\n'
        '      <div class="section-header">\n'
        '        <h2 id="top-heading" class="section-title">今日三大重點</h2>\n'
        '        <span class="section-subtitle">依重要度精選</span>\n'
        "      </div>\n"
        f"      {_render_top_cards(top_entries)}\n"
        "    </section>\n"
        "\n"
        '    <section class="highlight-grid" aria-label="關鍵字與學習建議">\n'
        '      <div class="panel-card" data-glow-card>\n'
        '        <div class="section-header">\n'
        '          <h2 class="section-title">今日關鍵字</h2>\n'
        '          <span class="section-subtitle">點擊可至快訊篩選</span>\n'
        "        </div>\n"
        f"        {keywords_html}\n"
        "      </div>\n"
        '      <div class="panel-card learn-card" data-glow-card>\n'
        '        <div class="section-header">\n'
        '          <h2 class="section-title">今天可以學什麼</h2>\n'
        '          <span class="section-subtitle">動手試試看</span>\n'
        "        </div>\n"
        f"        {learn_body}\n"
        "      </div>\n"
        "    </section>\n"
        "\n"
        '    <section class="section" aria-labelledby="other-heading">\n'
        '      <div class="section-header">\n'
        '        <h2 id="other-heading" class="section-title">其他消息</h2>\n'
        f'        <span class="section-subtitle">共 {len(other_entries)} 則，依分類整理</span>\n'
        "      </div>\n"
        f"{_render_other_categories(other_entries)}\n"
        "    </section>"
    )

    footer_extra = _render_sources_footer(issue["sources"], issue["generated_at"])
    return _render_layout(
        page_title=title,
        active_nav=active_nav,
        asset_prefix=asset_prefix,
        main_html=main_html,
        footer_extra_html=footer_extra,
    )


def _render_home_page(
    issue: dict[str, Any],
    *,
    total_issues: int,
    podcast: dict[str, Any] | None = None,
) -> str:
    """產出獨立的未來感旗艦首頁（Landing Portal + 當日精選日報）。"""
    issue_date = issue["date"]
    title = f"AI 每日日報 {issue_date}"
    entries = issue["entries"]
    top_entries, other_entries = _split_top_and_other(entries, issue["top_urls"])
    feed_href = "feed.html"
    archive_href = "archive.html"
    daily_href = f'daily/{issue["slug"]}.html'

    generated_label = _format_taipei_datetime(issue["generated_at"])
    high_score_count = sum(1 for e in entries if importance(e.get("score")) >= 8)
    ok_sources_count = sum(
        1
        for info in issue["sources"].values()
        if isinstance(info, dict) and not info.get("error")
    )
    total_sources_num = len(issue["sources"])
    source_stat_value = (
        f"{ok_sources_count}/{total_sources_num}"
        if total_sources_num
        else str(len({str(e.get("source") or "") for e in entries if e.get("source")}))
    )

    # 頂部平滑跑馬燈（僅取當期前 6 則，不重複印「另見」）
    ticker_items: list[str] = []
    for entry in entries[:6]:
        t_title = _esc(entry.get("title") or "（無標題）")
        t_href = _safe_href(entry.get("url"))
        t_src = _esc(_format_source_label(entry.get("source")))
        t_score = importance(entry.get("score"))
        t_score_txt = f'<span class="ticker-score">{t_score}/10</span>' if t_score > 0 else ""
        ticker_items.append(
            f'<a class="ticker-item" href="{t_href}" target="_blank" rel="noopener">'
            f'<span class="ticker-src">{t_src}</span>'
            f"{t_score_txt}"
            f'<span class="ticker-title">{t_title}</span>'
            "</a>"
        )
    ticker_html = ""
    if ticker_items:
        # 複製一組讓純 CSS 跑馬燈無縫銜接
        track_content = "".join(ticker_items) + "".join(ticker_items)
        ticker_html = (
            '    <div class="ticker-bar" aria-label="今日精選快報跑馬燈">\n'
            '      <span class="ticker-label"><span class="live-dot" aria-hidden="true"></span>HOT</span>\n'
            '      <div class="ticker-viewport">\n'
            f'        <div class="ticker-track">{track_content}</div>\n'
            "      </div>\n"
            "    </div>\n"
        )

    # 右欄焦點雷達卡（今日 No.1 頭條）
    spotlight_html = '<div class="empty-state">今日尚無頭條資料。</div>'
    if top_entries:
        lead = top_entries[0]
        lead_title = _esc(lead.get("title") or "（無標題）")
        lead_summary = _esc(lead.get("summary") or "")
        lead_href = _safe_href(lead.get("url"))
        lead_cat = str(lead.get("category") or "重點")
        lead_cat_cls = _category_badge_class(lead_cat)
        lead_src = _esc(_format_source_label(lead.get("source")))
        lead_score = importance(lead.get("score"))
        score_ring = (
            f'<div class="radar-score"><strong>{lead_score}</strong><span>/10</span></div>'
            if lead_score > 0
            else ""
        )
        spotlight_html = (
            '      <article class="radar-card" data-glow-card data-tilt-card>\n'
            '        <div class="radar-head">\n'
            '          <span class="radar-tag">📡 今日頭號焦點</span>\n'
            f'          <span class="badge {lead_cat_cls}">{_esc(lead_cat)}</span>\n'
            "        </div>\n"
            '        <div class="radar-body">\n'
            f"          {score_ring}\n"
            '          <div class="radar-copy">\n'
            f'            <h2 class="radar-title"><a href="{lead_href}" target="_blank" rel="noopener">{lead_title}</a></h2>\n'
            f'            <p class="radar-summary">{lead_summary}</p>\n'
            "          </div>\n"
            "        </div>\n"
            '        <div class="radar-foot">\n'
            f'          <span class="source-tag">來源：{lead_src}</span>\n'
            f'          <a class="origin-link" href="{lead_href}" target="_blank" rel="noopener">立即閱讀原文 ↗</a>\n'
            "        </div>\n"
            "      </article>"
        )

    keywords_html = _render_keywords_chips(issue["keywords"], feed_href=feed_href)
    if not keywords_html:
        keywords_html = '<p class="card-summary">今天沒有明顯上升的關鍵字。</p>'

    learn = issue["learn"]
    if learn:
        learn_title = _esc(learn.get("title") or "（無標題）")
        learn_summary = _esc(learn.get("summary") or "")
        learn_href = _safe_href(learn.get("url"))
        learn_cat = str(learn.get("category") or "應用")
        learn_cat_cls = _category_badge_class(learn_cat)
        learn_body = (
            f'<span class="badge {learn_cat_cls}">{_esc(learn_cat)}</span>\n'
            f'        <h3 class="learn-title"><a href="{learn_href}" target="_blank" rel="noopener">{learn_title}</a></h3>\n'
            f'        <p class="learn-summary">{learn_summary}</p>\n'
            f'        <a class="origin-link" href="{learn_href}" target="_blank" rel="noopener">前往原文 ↗</a>'
        )
    else:
        learn_body = '<p class="learn-summary">今天沒有推薦。</p>'

    updated_chip = (
        f'<span class="hero-meta-item" data-home-updated-label>更新於 {_esc(generated_label)}（台灣時間）</span>'
        if generated_label
        else '<span class="hero-meta-item" data-home-updated-label>即時自動更新中</span>'
    )

    main_html = (
        f"{ticker_html}"
        '    <section class="portal-hero hero-futuristic" data-glow-card>\n'
        '      <div class="hero-scanline" aria-hidden="true"></div>\n'
        '      <span class="hud-corner hud-tl" aria-hidden="true"></span>\n'
        '      <span class="hud-corner hud-tr" aria-hidden="true"></span>\n'
        '      <span class="hud-corner hud-bl" aria-hidden="true"></span>\n'
        '      <span class="hud-corner hud-br" aria-hidden="true"></span>\n'
        '      <div class="portal-grid">\n'
        '        <div class="portal-left">\n'
        '          <div class="portal-pill">\n'
        '            <span class="live-dot" aria-hidden="true"></span>\n'
        f'            <span>{_esc(title)} · 全自動 AI 情報引擎運作中</span>\n'
        "          </div>\n"
        '          <h1 class="portal-headline">掌握全球 AI 浪潮<br><span>每天 3 分鐘，直擊最關鍵突破</span></h1>\n'
        '          <p class="portal-lead">完全免費、免登入的 AI 全自動情報平台。自動追蹤全球 AI 官方實驗室、開源模型、GitHub 趨勢、論文與科技媒體；持續增量更新最新快訊，並於每天台灣時間 07:00 準時出刊精選日報與 4 國語言 Podcast。</p>\n'
        '          <div class="portal-cta-row">\n'
        f'            <a class="btn-portal-primary" href="{_esc(feed_href)}">⚡ 瀏覽即時快訊時間軸 →</a>\n'
        f'            <a class="btn-portal-secondary" href="{_esc(archive_href)}">📚 瀏覽歷期日報存檔</a>\n'
        "          </div>\n"
        '          <div class="portal-quick-feeds">\n'
        '            <span class="quick-spec-chip">100% 完全免費</span>\n'
        '            <span class="quick-spec-chip">33 個全球與台日韓 AI 來源</span>\n'
        '            <span class="quick-spec-chip">即時滾動更新</span>\n'
        '            <span class="quick-spec-chip">免登入 · AI 全自動生成</span>\n'
        "          </div>\n"
        '          <div class="hero-meta portal-meta">\n'
        f'            <span class="hero-meta-item">本期共 {len(entries)} 則精選</span>\n'
        f"            {updated_chip}\n"
        f'            <a class="hero-meta-item" href="{_esc(daily_href)}">獨立閱讀本期 →</a>\n'
        f'            <a class="hero-meta-item" href="{_esc(archive_href)}">歷期存檔（共 {total_issues} 期）</a>\n'
        "          </div>\n"
        "        </div>\n"
        '        <div class="portal-right">\n'
        f"{spotlight_html}\n"
        '          <div class="portal-mini-stats" aria-label="即時情報統計">\n'
        '            <div class="stat-item"><span class="stat-value">'
        f"{len(entries)}"
        '</span><span class="stat-label">今日精選消息</span></div>\n'
        '            <div class="stat-item"><span class="stat-value">'
        f"{_esc(source_stat_value)}"
        '</span><span class="stat-label">活躍資訊來源</span></div>\n'
        '            <div class="stat-item"><span class="stat-value">'
        f"{high_score_count}"
        '</span><span class="stat-label">重點快報 ≥8分</span></div>\n'
        '            <div class="stat-item"><span class="stat-value">'
        f'{len(issue["keywords"])}'
        '</span><span class="stat-label">上升關鍵字</span></div>\n'
        "          </div>\n"
        "        </div>\n"
        "      </div>\n"
        "    </section>\n"
        "\n"
        f"{_render_podcast_player(podcast, asset_prefix='')}"
        '    <section id="home-live-wire" class="section live-wire-section is-hidden" data-home-live-wire aria-labelledby="live-wire-heading">\n'
        '      <div class="section-header live-wire-header">\n'
        '        <div class="live-wire-title-wrap">\n'
        '          <span class="live-wire-pill"><span class="live-dot" aria-hidden="true"></span>LIVE</span>\n'
        '          <h2 id="live-wire-heading" class="section-title">全球 AI 即時最新快訊</h2>\n'
        '          <span class="live-wire-updated" data-live-wire-updated>同步中…</span>\n'
        "        </div>\n"
        '        <div class="live-wire-actions">\n'
        '          <button type="button" class="btn btn-sm" data-live-wire-refresh>🔄 立即刷新</button>\n'
        f'          <a class="section-link" href="{_esc(feed_href)}">查看全部即時快訊 →</a>\n'
        "        </div>\n"
        "      </div>\n"
        '      <div class="live-wire-cats" data-live-wire-cats role="tablist" aria-label="即時快訊分類">\n'
        '        <button type="button" class="live-cat-btn is-active" data-live-cat="all">全部最新</button>\n'
        '        <button type="button" class="live-cat-btn" data-live-cat="模型">模型</button>\n'
        '        <button type="button" class="live-cat-btn" data-live-cat="產業">產業</button>\n'
        '        <button type="button" class="live-cat-btn" data-live-cat="工具">工具</button>\n'
        '        <button type="button" class="live-cat-btn" data-live-cat="開源">開源</button>\n'
        '        <button type="button" class="live-cat-btn" data-live-cat="研究">研究</button>\n'
        "      </div>\n"
        '      <div class="live-wire-grid" data-live-wire-grid></div>\n'
        "    </section>\n"
        "\n"
        '    <section class="bento-features" aria-label="網站核心亮點">\n'
        '      <div class="bento-card" data-glow-card>\n'
        '        <div class="bento-icon">⚡</div>\n'
        '        <h3 class="bento-title">每 30 分鐘全自動追蹤</h3>\n'
        '        <p class="bento-desc">串接 OpenAI、DeepMind、NVIDIA、Meta、GitHub AI、Hugging Face 與台灣科技媒體，零時差掌握第一手消息。</p>\n'
        "      </div>\n"
        '      <div class="bento-card" data-glow-card>\n'
        '        <div class="bento-icon">🧠</div>\n'
        '        <h3 class="bento-title">AI 去噪與同事件合併</h3>\n'
        '        <p class="bento-desc">自動網址去重、多來源同一事件彙整與重要度評分，每則皆附繁體中文精要與原文連結。</p>\n'
        "      </div>\n"
        '      <div class="bento-card" data-glow-card>\n'
        '        <div class="bento-icon">🆓</div>\n'
        '        <h3 class="bento-title">完全免費 · 即開即讀</h3>\n'
        '        <p class="bento-desc">免註冊、零廣告；支援即時全文搜尋、來源與分類篩選、個人關鍵字雷達追蹤與收藏書籤。</p>\n'
        "      </div>\n"
        "    </section>\n"
        "\n"
        '    <section class="section" aria-labelledby="top-heading">\n'
        '      <div class="section-header">\n'
        '        <h2 id="top-heading" class="section-title">今日三大重點</h2>\n'
        f'        <a class="section-link" href="{_esc(feed_href)}">前往即時快訊時間軸 →</a>\n'
        "      </div>\n"
        f"      {_render_top_cards(top_entries)}\n"
        "    </section>\n"
        "\n"
        '    <section class="highlight-grid" aria-label="關鍵字與學習建議">\n'
        '      <div class="panel-card" data-glow-card>\n'
        '        <div class="section-header">\n'
        '          <h2 class="section-title">今日關鍵字</h2>\n'
        '          <span class="section-subtitle">點擊可至快訊篩選</span>\n'
        "        </div>\n"
        f"        {keywords_html}\n"
        "      </div>\n"
        '      <div class="panel-card learn-card" data-glow-card>\n'
        '        <div class="section-header">\n'
        '          <h2 class="section-title">今天可以學什麼</h2>\n'
        '          <span class="section-subtitle">動手試試看</span>\n'
        "        </div>\n"
        f"        {learn_body}\n"
        "      </div>\n"
        "    </section>\n"
        "\n"
        '    <section class="section" aria-labelledby="other-heading">\n'
        '      <div class="section-header">\n'
        '        <h2 id="other-heading" class="section-title">其他消息</h2>\n'
        f'        <span class="section-subtitle">共 {len(other_entries)} 則，依分類整理</span>\n'
        "      </div>\n"
        f"{_render_other_categories(other_entries)}\n"
        "    </section>\n"
        "\n"
        '    <section class="cta-banner" data-glow-card aria-label="即時快訊探索入口">\n'
        '      <div class="cta-banner-copy">\n'
        '        <div class="hero-kicker">FREE &amp; REAL-TIME · 免費即時體驗</div>\n'
        '        <h2 class="cta-banner-title">想即時搜尋最新 AI 動態或追蹤特定主題？</h2>\n'
        '        <p class="cta-banner-desc">前往即時快訊頁，可依來源與分類即時篩選，並用瀏覽器本機儲存自訂你的關鍵字雷達與收藏清單。</p>\n'
        "      </div>\n"
        '      <div class="cta-banner-actions">\n'
        f'        <a class="btn-portal-primary" href="{_esc(feed_href)}">⚡ 探索即時快訊時間軸</a>\n'
        f'        <a class="btn-portal-secondary" href="{_esc(archive_href)}">📚 瀏覽歷期日報存檔</a>\n'
        "      </div>\n"
        "    </section>"
    )

    footer_extra = _render_sources_footer(issue["sources"], issue["generated_at"])
    return _render_layout(
        page_title=title,
        active_nav="daily",
        asset_prefix="",
        main_html=main_html,
        footer_extra_html=footer_extra,
    )


def _render_empty_index() -> str:
    main_html = (
        '    <section class="hero">\n'
        '      <div class="hero-kicker">AI DAILY BRIEFING</div>\n'
        '      <h1 class="hero-title">AI 每日日報</h1>\n'
        '      <div class="hero-meta"><span class="hero-meta-item">目前尚無日報資料</span></div>\n'
        "    </section>\n"
        '    <div class="empty-state">尚未產生任何日報 JSON，請先執行日報抓取流程後再建置網站。</div>'
    )
    return _render_layout(
        page_title="AI 每日日報",
        active_nav="daily",
        asset_prefix="",
        main_html=main_html,
    )


def _render_feed_page(
    issues: list[dict[str, Any]], feed_data: dict[str, Any] | None = None
) -> str:
    recent_issues = issues[:3]
    feed_records: list[tuple[datetime, int, int, str, dict[str, Any]]] = []
    min_dt = datetime(1970, 1, 1, tzinfo=timezone.utc)

    seq = 0
    if feed_data is not None:
        fallback_day = _format_taipei_date(feed_data["updated_at"], "未知日期")
        for entry in feed_data["entries"]:
            if not isinstance(entry, dict):
                continue
            parsed_dt = _parse_iso_datetime(entry.get("published_at"))
            sort_dt = parsed_dt.astimezone(timezone.utc) if parsed_dt else min_dt
            score = importance(entry.get("score"))
            feed_records.append((sort_dt, score, -seq, fallback_day, entry))
            seq += 1
    else:
        for issue in recent_issues:
            issue_date = issue["date"]
            for entry in issue["entries"]:
                parsed_dt = _parse_iso_datetime(entry.get("published_at"))
                sort_dt = parsed_dt.astimezone(timezone.utc) if parsed_dt else min_dt
                score = importance(entry.get("score"))
                feed_records.append((sort_dt, score, -seq, issue_date, entry))
                seq += 1

    feed_records.sort(key=lambda rec: (rec[0], rec[1], rec[2]), reverse=True)

    cat_counts: dict[str, int] = {cat: 0 for cat in CATEGORIES}
    source_counts: dict[str, int] = {}
    important_count = 0
    for _, _, _, _, entry in feed_records:
        cat = str(entry.get("category") or "產業")
        if cat in cat_counts:
            cat_counts[cat] += 1
        src_label = _format_source_label(entry.get("source"))
        source_counts[src_label] = source_counts.get(src_label, 0) + 1
        if importance(entry.get("score")) >= 8:
            important_count += 1

    filter_buttons = [
        f'<button type="button" class="filter-btn is-active" data-filter-category="ALL" aria-pressed="true">'
        f"全部 ({len(feed_records)})</button>"
    ]
    for cat in CATEGORIES:
        filter_buttons.append(
            f'<button type="button" class="filter-btn" data-filter-category="{_esc(cat)}" aria-pressed="false">'
            f"{_esc(cat)} ({cat_counts[cat]})</button>"
        )

    source_options = ['<option value="ALL">全部來源</option>']
    for src_label, cnt in sorted(source_counts.items(), key=lambda kv: (-kv[1], kv[0])):
        source_options.append(
            f'<option value="{_esc(src_label)}">{_esc(src_label)} ({cnt})</option>'
        )

    grouped_by_day: list[tuple[str, list[tuple[str, dict[str, Any]]]]] = []
    day_index: dict[str, int] = {}
    for _, _, _, issue_date, entry in feed_records:
        day_label = _format_taipei_date(entry.get("published_at"), issue_date)
        if day_label not in day_index:
            day_index[day_label] = len(grouped_by_day)
            grouped_by_day.append((day_label, []))
        grouped_by_day[day_index[day_label]][1].append((issue_date, entry))

    groups_html: list[str] = []
    for day_label, day_items in grouped_by_day:
        items_html: list[str] = []
        for _, entry in day_items:
            title = str(entry.get("title") or "（無標題）")
            summary = str(entry.get("summary") or "")
            raw_url = str(entry.get("url") or "").strip()
            href = _safe_href(raw_url)
            category = str(entry.get("category") or "產業")
            cat_cls = _category_badge_class(category)
            raw_source = str(entry.get("source") or "")
            source_label = _format_source_label(raw_source)
            published_raw = str(entry.get("published_at") or "").strip()
            taipei_full = _format_taipei_datetime(published_raw)
            taipei_clock = _format_taipei_clock(published_raw)
            score = importance(entry.get("score"))
            is_important = score >= 8
            item_cls = "feed-item is-important" if is_important else "feed-item"
            entry_kws = entry.get("keywords") if isinstance(entry.get("keywords"), list) else []
            kws_html = _render_keywords_chips(entry_kws, feed_href="", mini=True)
            related_html = _render_related_links(entry)
            related_line = f"            {related_html}\n" if related_html else ""

            search_blob = " ".join(
                [
                    title,
                    summary,
                    category,
                    source_label,
                    raw_source,
                    " ".join(str(k) for k in entry_kws),
                ]
            ).lower()

            important_badge = (
                '<span class="badge badge-breaking">重點</span>' if is_important else ""
            )

            items_html.append(
                f'          <article class="{item_cls}" data-glow-card '
                f'data-category="{_esc(category)}" '
                f'data-source="{_esc(source_label)}" '
                f'data-score="{score}" '
                f'data-url="{_esc(raw_url)}" '
                f'data-search-text="{_esc(search_blob)}">\n'
                '            <div class="feed-item-top">\n'
                f'              <time class="feed-time" datetime="{_esc(published_raw)}" '
                f'data-published-at="{_esc(published_raw)}" '
                f'title="{_esc(taipei_full)}">{_esc(taipei_full or taipei_clock)}</time>\n'
                f'              <span class="feed-clock">{_esc(taipei_clock)}</span>\n'
                f'              <span class="badge {cat_cls}">{_esc(category)}</span>\n'
                f"              {important_badge}\n"
                f'              <span class="source-tag">{_esc(source_label)}</span>\n'
                '              <span class="badge badge-track track-hit-badge">★ 追蹤命中</span>\n'
                "            </div>\n"
                f'            <h3 class="feed-title"><a href="{href}" target="_blank" rel="noopener">{_esc(title)}</a></h3>\n'
                f'            <p class="feed-summary">{_esc(summary)}</p>\n'
                f"{related_line}"
                '            <div class="feed-foot">\n'
                f"              <div>{kws_html}</div>\n"
                f"              {_render_item_actions(raw_url, href)}\n"
                "            </div>\n"
                "          </article>"
            )

        groups_html.append(
            '      <section class="timeline-group">\n'
            '        <div class="timeline-date">\n'
            f"          <span>{_esc(day_label)}</span>\n"
            f'          <span class="category-count">{len(day_items)} 則快訊</span>\n'
            "        </div>\n"
            '        <div class="timeline-list">\n'
            + "\n".join(items_html)
            + "\n        </div>\n"
            "      </section>"
        )

    empty_timeline_msg = (
        '<div class="empty-state">目前尚無快訊資料。</div>'
        if feed_data is not None
        else '<div class="empty-state">最近 3 期尚無快訊資料。</div>'
    )
    timeline_content = "\n".join(groups_html) if groups_html else empty_timeline_msg

    hero_meta_lines = [
        f'          <span class="hero-meta-item">共 {len(feed_records)} 則快訊</span>'
    ]
    footer_extra = ""
    if feed_data is not None:
        updated_label = _format_taipei_datetime(feed_data["updated_at"])
        if updated_label:
            hero_meta_lines.append(
                f'          <span class="hero-meta-item">更新於 {_esc(updated_label)}</span>'
            )
        footer_extra = _render_sources_footer(
            feed_data["sources"], feed_data["updated_at"]
        )
    else:
        date_span = ""
        if recent_issues:
            newest = recent_issues[0]["date"]
            oldest = recent_issues[-1]["date"]
            date_span = (
                f"涵蓋 {oldest} ～ {newest}（近 {len(recent_issues)} 期）"
                if newest != oldest
                else f"涵蓋 {newest}"
            )
        hero_meta_lines.append(
            f'          <span class="hero-meta-item">{_esc(date_span)}</span>'
        )
    hero_meta_html = "\n".join(hero_meta_lines)

    current_updated_iso = (
        feed_data["updated_at"]
        if feed_data is not None
        else (recent_issues[0]["generated_at"] if recent_issues else "")
    )

    main_html = (
        f'    <div data-feed-page data-feed-updated="{_esc(current_updated_iso)}" data-feed-json="feed.json">\n'
        '      <section class="hero hero-futuristic" data-glow-card>\n'
        '        <div class="hero-scanline" aria-hidden="true"></div>\n'
        '        <span class="hud-corner hud-tl" aria-hidden="true"></span>\n'
        '        <span class="hud-corner hud-tr" aria-hidden="true"></span>\n'
        '        <span class="hud-corner hud-bl" aria-hidden="true"></span>\n'
        '        <span class="hud-corner hud-br" aria-hidden="true"></span>\n'
        '        <div class="hero-top-row">\n'
        '          <div class="hero-kicker"><span class="live-dot" aria-hidden="true"></span>LIVE AI STREAM · 快訊時間軸</div>\n'
        '          <div class="hero-actions">\n'
        '            <button type="button" id="check-live-btn" class="btn btn-sm">🔄 檢查新快訊</button>\n'
        "          </div>\n"
        "        </div>\n"
        '        <h1 class="hero-title">AI 即時快訊</h1>\n'
        '        <div class="hero-meta">\n'
        f"{hero_meta_html}\n"
        "        </div>\n"
        "      </section>\n"
        "\n"
        '      <div id="live-update-banner" class="live-banner is-hidden" role="status">\n'
        '        <span id="live-update-text">偵測到最新快訊！</span>\n'
        '        <button type="button" id="live-reload-btn" class="btn btn-primary btn-sm">立即載入最新內容</button>\n'
        "      </div>\n"
        "\n"
        '      <section class="feed-controls" aria-label="快訊篩選與個人化追蹤">\n'
        '        <div class="search-toolbar">\n'
        '          <input id="feed-search-input" class="tracker-input search-input" type="search" '
        'placeholder="🔎 即時搜尋新聞標題、摘要、來源或關鍵字..." autocomplete="off">\n'
        '          <select id="source-filter" class="source-select" aria-label="依來源篩選">\n'
        f'            {"".join(source_options)}\n'
        "          </select>\n"
        f'          <button type="button" id="important-only-toggle" class="btn btn-toggle" aria-pressed="false">⚡ 只看重點 ({important_count})</button>\n'
        '          <button type="button" id="bookmarks-only-toggle" class="btn btn-toggle" aria-pressed="false">🔖 收藏 (0)</button>\n'
        "        </div>\n"
        '        <div class="filter-bar" role="group" aria-label="依分類篩選">\n'
        f'          {"".join(filter_buttons)}\n'
        "        </div>\n"
        '        <div class="tracker-panel">\n'
        '          <div class="tracker-header">\n'
        '            <label class="tracker-label" for="tracker-input">我追蹤的關鍵字</label>\n'
        '            <button type="button" id="tracked-only-toggle" class="btn btn-toggle" aria-pressed="false">★ 只看追蹤的 (0)</button>\n'
        "          </div>\n"
        '          <form id="tracker-form" class="tracker-form">\n'
        '            <input id="tracker-input" class="tracker-input" type="text" '
        'placeholder="輸入關鍵字（如 GPT-6、Agent、NVIDIA），按 Enter 加入" autocomplete="off">\n'
        '            <button type="submit" class="btn btn-primary">加入追蹤</button>\n'
        "          </form>\n"
        '          <div id="tracked-tags" class="tracked-tags"></div>\n'
        f'          <div id="feed-status" class="feed-status">顯示 {len(feed_records)} / {len(feed_records)} 則快訊</div>\n'
        "        </div>\n"
        "      </section>\n"
        "\n"
        f"{timeline_content}\n"
        '      <div id="feed-empty" class="empty-state is-hidden">\n'
        "        <p>目前沒有符合篩選條件的快訊。</p>\n"
        '        <button type="button" id="feed-reset-btn" class="btn">重設篩選</button>\n'
        "      </div>\n"
        "    </div>"
    )

    return _render_layout(
        page_title="AI 即時快訊 · AI 每日日報",
        active_nav="feed",
        asset_prefix="",
        main_html=main_html,
        footer_extra_html=footer_extra,
    )


def _render_archive_page(issues: list[dict[str, Any]]) -> str:
    if not issues:
        cards_html = '<div class="empty-state">目前尚無歷史日報。</div>'
    else:
        cards: list[str] = []
        for idx, issue in enumerate(issues):
            issue_date = issue["date"]
            slug = issue["slug"]
            entries = issue["entries"]
            top_entries, _ = _split_top_and_other(entries, issue["top_urls"])
            latest_badge = '<span class="badge badge-latest">最新</span>' if idx == 0 else ""

            preview_items = []
            for top_entry in top_entries[:3]:
                preview_items.append(
                    f'<li>{_esc(top_entry.get("title") or "（無標題）")}</li>'
                )
            preview_html = (
                f'<ul class="archive-preview">{"".join(preview_items)}</ul>'
                if preview_items
                else ""
            )
            kws_html = _render_keywords_chips(issue["keywords"], feed_href="feed.html", mini=True)

            cards.append(
                '      <article class="archive-card">\n'
                '        <div class="archive-card-head">\n'
                f'          <h2 class="archive-title"><a href="daily/{_esc(slug)}.html">AI 每日日報 {_esc(issue_date)}</a></h2>\n'
                f'          <div>{latest_badge} <span class="source-tag">共 {len(entries)} 則</span></div>\n'
                "        </div>\n"
                f"        {preview_html}\n"
                '        <div class="archive-foot">\n'
                f"          <div>{kws_html}</div>\n"
                f'          <a class="origin-link" href="daily/{_esc(slug)}.html">閱讀本期 →</a>\n'
                "        </div>\n"
                "      </article>"
            )
        cards_html = '<div class="archive-list">\n' + "\n".join(cards) + "\n    </div>"

    main_html = (
        '    <section class="hero">\n'
        '      <div class="hero-kicker">ARCHIVE · 歷期存檔</div>\n'
        '      <h1 class="hero-title">歷史日報</h1>\n'
        f'      <div class="hero-meta"><span class="hero-meta-item">共收錄 {len(issues)} 期，依日期由新到舊排列</span></div>\n'
        "    </section>\n"
        f"    {cards_html}"
    )

    return _render_layout(
        page_title="歷史日報 · AI 每日日報",
        active_nav="archive",
        asset_prefix="",
        main_html=main_html,
    )


def build_site(output_dir: str = "output", public_dir: str = "public") -> list[str]:
    """讀取 output_dir/*.json 並建置靜態網站到 public_dir，回傳產生的檔案路徑清單。"""
    out_path = Path(output_dir)
    pub_path = Path(public_dir)
    daily_dir = pub_path / "daily"
    assets_dir = pub_path / "assets"

    daily_dir.mkdir(parents=True, exist_ok=True)
    assets_dir.mkdir(parents=True, exist_ok=True)

    issues = _load_issues(out_path)
    podcasts = _load_podcasts(out_path)
    generated: list[str] = []

    if podcasts:
        audio_dir = pub_path / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        for pod_list in podcasts.values():
            for pod in pod_list:
                dst_mp3 = audio_dir / f'{pod["file_stem"]}.mp3'
                shutil.copy2(pod["mp3_path"], dst_mp3)
                generated.append(str(dst_mp3))

    for asset_name in ("style.css", "app.js"):
        src_asset = STATIC_DIR / asset_name
        dst_asset = assets_dir / asset_name
        dst_asset.write_text(src_asset.read_text(encoding="utf-8"), encoding="utf-8")
        generated.append(str(dst_asset))

    index_file = pub_path / "index.html"
    if issues:
        latest_pod = podcasts.get(issues[0]["slug"])
        index_html = _render_home_page(
            issues[0],
            total_issues=len(issues),
            podcast=latest_pod,
        )
    else:
        index_html = _render_empty_index()
    index_file.write_text(index_html, encoding="utf-8")
    generated.append(str(index_file))

    for idx, issue in enumerate(issues):
        newer = issues[idx - 1] if idx > 0 else None
        older = issues[idx + 1] if idx + 1 < len(issues) else None
        daily_file = daily_dir / f'{issue["slug"]}.html'
        daily_html = _render_daily_issue(
            issue,
            asset_prefix="../",
            active_nav="archive",
            newer_issue=newer,
            older_issue=older,
            podcast=podcasts.get(issue["slug"]),
        )
        daily_file.write_text(daily_html, encoding="utf-8")
        generated.append(str(daily_file))

    feed_data = _load_feed(out_path)
    feed_file = pub_path / "feed.html"
    feed_file.write_text(_render_feed_page(issues, feed_data=feed_data), encoding="utf-8")
    generated.append(str(feed_file))

    archive_file = pub_path / "archive.html"
    archive_file.write_text(_render_archive_page(issues), encoding="utf-8")
    generated.append(str(archive_file))

    return generated


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="建置 AI 每日日報靜態網站")
    parser.add_argument("--output-dir", default="output", help="日報 JSON 目錄")
    parser.add_argument("--public-dir", default="public", help="靜態網站輸出目錄")
    parser.add_argument(
        "--with-feeds",
        action="store_true",
        help="同時產出 rss.xml、daily.xml、feed.json、sitemap.xml、robots.txt",
    )
    parser.add_argument(
        "--site-url",
        default="https://ai-daily.example.com/",
        help="公開網站根網址（搭配 --with-feeds 使用）",
    )
    args = parser.parse_args(argv)

    files = build_site(output_dir=args.output_dir, public_dir=args.public_dir)
    if args.with_feeds:
        from site_builder.feeds import build_public_feeds

        files.extend(
            build_public_feeds(
                output_dir=args.output_dir,
                public_dir=args.public_dir,
                site_url=args.site_url,
            )
        )
    for path in files:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
