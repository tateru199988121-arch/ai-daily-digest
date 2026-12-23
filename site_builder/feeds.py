"""公開訂閱 Feed 建置器：產出 RSS 2.0、每日日報 RSS、JSON Feed 1.1、sitemap 與 robots.txt。"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import html
import json
import os
from pathlib import Path
import shutil
from typing import Any
from urllib.parse import urljoin, urlparse
from xml.sax.saxutils import escape as xml_escape

from core.lang_check import foreign_sentences, phrase_fits_lang, strip_foreign_sentences
from core.podcast_files import podcast_files
from core.score import importance
from store.digests import read_digest

TAIPEI_TZ = timezone(timedelta(hours=8))
STATIC_DIR = Path(__file__).resolve().parent / "static"

DEFAULT_SITE_URL = "https://ai-daily.example.com/"
LEGACY_SITE_URL = "https://tateru199988121-arch.github.io/ai-daily-digest/"
CUSTOM_DOMAIN_SITE_URL = "https://aidailycast.com/"
DEFAULT_SITE_TITLE = "AI 每日日報"
DEFAULT_PODCAST_OWNER_NAME = "AI Daily Digest"
DEFAULT_PODCAST_OWNER_EMAIL = "aipodcast19991231@gmail.com"
DEFAULT_SITE_DESCRIPTION = "每 30 分鐘自動更新的全球 AI 即時快訊與每日 07:00 精選中文日報，涵蓋官方部落格、開源專案、論文與科技媒體。"


def _normalize_site_url(site_url: str) -> str:
    cleaned = (site_url or DEFAULT_SITE_URL).strip()
    if not cleaned.startswith(("http://", "https://")):
        cleaned = DEFAULT_SITE_URL
    if not cleaned.endswith("/"):
        cleaned += "/"
    return cleaned


def _resolve_guid_base_url(site_url: str) -> str:
    normalized = _normalize_site_url(site_url)
    if normalized == CUSTOM_DOMAIN_SITE_URL:
        return LEGACY_SITE_URL
    return normalized


def _should_emit_new_feed_url(site_url: str) -> bool:
    return _normalize_site_url(site_url) == CUSTOM_DOMAIN_SITE_URL


def _custom_domain_host(site_url: str) -> str | None:
    host = (urlparse(site_url).hostname or "").strip().lower()
    if not host:
        return None
    if host == "github.io" or host.endswith(".github.io"):
        return None
    for reserved in ("example.com", "example.org", "example.net"):
        if host == reserved or host.endswith(f".{reserved}"):
            return None
    if host in {"localhost", "127.0.0.1", "::1"}:
        return None
    return host


def _parse_iso(value: Any) -> datetime | None:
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


def _rfc2822(value: Any, fallback: datetime) -> str:
    dt = _parse_iso(value) or fallback
    return format_datetime(dt.astimezone(timezone.utc))


def _load_issues(output_dir: Path) -> list[dict[str, Any]]:
    if not output_dir.exists():
        return []
    issues: list[dict[str, Any]] = []
    for json_path in sorted(output_dir.glob("*.json")):
        data = read_digest(json_path)
        if data is None:
            continue
        issue_date = data["date"]
        raw_entries = data["entries"]
        entries = sorted(
            (e for e in raw_entries if isinstance(e, dict)),
            key=lambda e: importance(e.get("score")),
            reverse=True,
        )
        issues.append(
            {
                "date": issue_date,
                "generated_at": str(data.get("generated_at") or "").strip(),
                "entries": entries,
                "top_urls": data.get("top_urls") if isinstance(data.get("top_urls"), list) else [],
                "keywords": data.get("keywords") if isinstance(data.get("keywords"), list) else [],
                "learn": data.get("learn") if isinstance(data.get("learn"), dict) else None,
                "sources": data.get("sources") if isinstance(data.get("sources"), dict) else {},
            }
        )
    issues.sort(key=lambda item: item["date"], reverse=True)
    return issues


def _load_feed(output_dir: Path) -> dict[str, Any] | None:
    feed_path = output_dir / "feed" / "feed.json"
    if not feed_path.is_file():
        return None
    data = json.loads(feed_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return None
    return {
        "updated_at": str(data.get("updated_at") or "").strip(),
        "attempted_at": data.get("attempted_at"),
        "successful_sources": data.get("successful_sources"),
        "entries": data.get("entries") if isinstance(data.get("entries"), list) else [],
        "sources": data.get("sources") if isinstance(data.get("sources"), dict) else {},
    }


def _collect_feed_entries(
    issues: list[dict[str, Any]], feed_data: dict[str, Any] | None
) -> tuple[str, list[dict[str, Any]]]:
    if feed_data is not None:
        updated_at = feed_data["updated_at"]
        raw_entries = [e for e in feed_data["entries"] if isinstance(e, dict)]
    else:
        updated_at = issues[0]["generated_at"] if issues else ""
        raw_entries = []
        for issue in issues[:3]:
            raw_entries.extend(e for e in issue["entries"] if isinstance(e, dict))

    min_dt = datetime(1970, 1, 1, tzinfo=timezone.utc)
    ordered = sorted(
        raw_entries,
        key=lambda entry: (
            (_parse_iso(entry.get("published_at")) or min_dt).astimezone(timezone.utc),
            importance(entry.get("score")),
        ),
        reverse=True,
    )
    return updated_at, ordered


def _render_rss_feed(
    *,
    title: str,
    link: str,
    self_url: str,
    description: str,
    updated_at: str,
    items_xml: list[str],
) -> str:
    last_build_at = _parse_iso(updated_at)
    last_build = (
        f"    <lastBuildDate>{format_datetime(last_build_at.astimezone(timezone.utc))}</lastBuildDate>\n"
        if last_build_at is not None else ""
    )
    joined_items = "\n".join(items_xml)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        f"    <title>{xml_escape(title)}</title>\n"
        f"    <link>{xml_escape(link)}</link>\n"
        f'    <atom:link href="{xml_escape(self_url)}" rel="self" type="application/rss+xml" />\n'
        f"    <description>{xml_escape(description)}</description>\n"
        "    <language>zh-Hant</language>\n"
        f"{last_build}"
        "    <ttl>30</ttl>\n"
        f"{joined_items}\n"
        "  </channel>\n"
        "</rss>\n"
    )


def _render_stream_rss(
    entries: list[dict[str, Any]], updated_at: str, site_url: str
) -> str:
    now_utc = datetime.now(timezone.utc)
    items_xml: list[str] = []
    for entry in entries[:100]:
        title = str(entry.get("title") or "（無標題）")
        url = str(entry.get("url") or site_url)
        summary = str(entry.get("summary") or "")
        category = str(entry.get("category") or "產業")
        source = str(entry.get("source") or "")
        score = importance(entry.get("score"))
        pub_date = _rfc2822(entry.get("published_at"), now_utc)

        meta = f"[{category}]"
        if source:
            meta += f" 來源：{source}"
        if score > 0:
            meta += f" · 重要度 {score}/10"
        desc = f"{meta}\n\n{summary}" if summary else meta

        items_xml.append(
            "    <item>\n"
            f"      <title>{xml_escape(title)}</title>\n"
            f"      <link>{xml_escape(url)}</link>\n"
            f'      <guid isPermaLink="true">{xml_escape(url)}</guid>\n'
            f"      <pubDate>{xml_escape(pub_date)}</pubDate>\n"
            f"      <category>{xml_escape(category)}</category>\n"
            f"      <description>{xml_escape(desc)}</description>\n"
            "    </item>"
        )

    return _render_rss_feed(
        title=f"{DEFAULT_SITE_TITLE} · 即時快訊",
        link=urljoin(site_url, "feed.html"),
        self_url=urljoin(site_url, "rss.xml"),
        description=DEFAULT_SITE_DESCRIPTION,
        updated_at=updated_at,
        items_xml=items_xml,
    )


def _render_daily_rss(issues: list[dict[str, Any]], site_url: str) -> str:
    now_utc = datetime.now(timezone.utc)
    guid_base_url = _resolve_guid_base_url(site_url)
    items_xml: list[str] = []
    for issue in issues[:30]:
        issue_date = issue["date"]
        issue_url = urljoin(site_url, f"daily/{issue_date}.html")
        guid_url = urljoin(guid_base_url, f"daily/{issue_date}.html")
        entries = issue["entries"]
        has_scored = any(importance(e.get("score")) > 0 for e in entries)
        top_urls = set(issue["top_urls"][:3])
        top_entries = [
            e
            for e in entries
            if str(e.get("url") or "") in top_urls
            and (not has_scored or importance(e.get("score")) > 0)
        ]
        if not top_entries:
            top_entries = entries[:3]
        top_entries = sorted(
            top_entries, key=lambda e: importance(e.get("score")), reverse=True
        )

        parts: list[str] = [f"<p>本期共收錄 {len(entries)} 則精選 AI 消息。</p>"]
        if top_entries:
            parts.append("<h3>今日重點</h3><ol>")
            for entry in top_entries[:3]:
                t = html.escape(str(entry.get("title") or ""))
                s = html.escape(str(entry.get("summary") or ""))
                u = html.escape(str(entry.get("url") or "#"), quote=True)
                parts.append(f'<li><a href="{u}"><strong>{t}</strong></a><br>{s}</li>')
            parts.append("</ol>")
        if issue["keywords"]:
            kws = "、".join(f"#{html.escape(str(k))}" for k in issue["keywords"])
            parts.append(f"<p><strong>今日關鍵字：</strong>{kws}</p>")
        if issue["learn"]:
            lt = html.escape(str(issue["learn"].get("title") or ""))
            ls = html.escape(str(issue["learn"].get("summary") or ""))
            lu = html.escape(str(issue["learn"].get("url") or "#"), quote=True)
            parts.append(
                f'<h3>今天可以學什麼</h3><p><a href="{lu}"><strong>{lt}</strong></a>：{ls}</p>'
            )
        parts.append(f'<p><a href="{html.escape(issue_url, quote=True)}">前往網站閱讀完整日報 →</a></p>')

        pub_date = _rfc2822(issue["generated_at"], now_utc)
        items_xml.append(
            "    <item>\n"
            f"      <title>{xml_escape(f'AI 每日日報 {issue_date}（共 {len(entries)} 則精選）')}</title>\n"
            f"      <link>{xml_escape(issue_url)}</link>\n"
            f'      <guid isPermaLink="true">{xml_escape(guid_url)}</guid>\n'
            f"      <pubDate>{xml_escape(pub_date)}</pubDate>\n"
            "      <category>每日日報</category>\n"
            f"      <description>{xml_escape(''.join(parts))}</description>\n"
            "    </item>"
        )

    latest_updated = issues[0]["generated_at"] if issues else ""
    return _render_rss_feed(
        title=f"{DEFAULT_SITE_TITLE} · 每日精選（07:00 出刊）",
        link=site_url,
        self_url=urljoin(site_url, "daily.xml"),
        description="每天台灣時間 07:00 出刊的 AI 每日精選日報，適合 RSS 閱讀器與自動 Email 電子報訂閱。",
        updated_at=latest_updated,
        items_xml=items_xml,
    )


def _render_json_feed(
    entries: list[dict[str, Any]],
    updated_at: str,
    site_url: str,
    sources_status: dict[str, Any],
    sync_metadata: dict[str, Any],
) -> str:
    items: list[dict[str, Any]] = []
    for entry in entries[:120]:
        url = str(entry.get("url") or "")
        if not url:
            continue
        keywords = entry.get("keywords") if isinstance(entry.get("keywords"), list) else []
        category = str(entry.get("category") or "產業")
        tags = [category] + [str(k) for k in keywords if str(k).strip()]
        items.append(
            {
                "id": url,
                "url": url,
                "title": str(entry.get("title") or "（無標題）"),
                "content_text": str(entry.get("summary") or ""),
                "date_published": str(entry.get("published_at") or ""),
                "tags": tags,
                "_ai_daily": {
                    "category": category,
                    "score": importance(entry.get("score")),
                    "source": str(entry.get("source") or ""),
                    "keywords": [str(k) for k in keywords],
                    "related": entry.get("related")
                    if isinstance(entry.get("related"), list)
                    else [],
                },
            }
        )

    payload = {
        "version": "https://jsonfeed.org/version/1.1",
        "title": f"{DEFAULT_SITE_TITLE} · 即時快訊",
        "home_page_url": site_url,
        "feed_url": urljoin(site_url, "feed.json"),
        "description": DEFAULT_SITE_DESCRIPTION,
        "language": "zh-Hant",
        "_ai_daily": {
            "updated_at": updated_at,
            **sync_metadata,
            "total_items": len(items),
            "sources": sources_status,
        },
        "items": items,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def _render_sitemap(issues: list[dict[str, Any]], site_url: str) -> str:
    urls: list[tuple[str, str]] = [
        (site_url, "daily"),
        (urljoin(site_url, "feed.html"), "hourly"),
        (urljoin(site_url, "archive.html"), "daily"),
    ]
    for issue in issues:
        urls.append((urljoin(site_url, f"daily/{issue['date']}.html"), "weekly"))

    url_nodes = [
        f"  <url><loc>{xml_escape(u)}</loc><changefreq>{freq}</changefreq></url>"
        for u, freq in urls
    ]
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(url_nodes)
        + "\n</urlset>\n"
    )


def _render_robots(site_url: str) -> str:
    return (
        "User-agent: *\n"
        "Allow: /\n"
        f"Sitemap: {urljoin(site_url, 'sitemap.xml')}\n"
    )


PODCAST_FEED_SPECS: dict[str, dict[str, str]] = {
    "zh-TW": {
        "filename": "podcast.xml",
        "suffix": "",
        "cover": "cover-zh.jpg",
        "language": "zh-tw",
        "title": f"{DEFAULT_SITE_TITLE} · 通勤雙人 Podcast",
        "description": (
            "由 AI 全自動抓取全球 AI 新聞、論文與開源情報並每日生成播報的 AI 日報 Podcast。"
            "每天自動排程更新，依當日重要新聞動態調整片長，由 AI 雙人自然台灣口語帶你通勤掌握焦點。"
            f"任何聽眾意見回饋（Feedback）、廣告置入、品牌贊助或商務合作，歡迎來信：{DEFAULT_PODCAST_OWNER_EMAIL}"
        ),
        "episode_footer": f"\n\n---\n本節目由 AI 全自動抓取新聞與生成播報｜意見回饋（Feedback）／廣告置入與商務合作請聯絡：{DEFAULT_PODCAST_OWNER_EMAIL}",
    },
    "ja": {
        "filename": "podcast-ja.xml",
        "suffix": "-ja",
        "cover": "cover-ja.jpg",
        "language": "ja",
        "title": "AI デイリー速報 · 通勤AIポッドキャスト",
        "description": (
            "世界の最新AIニュース・論文・オープンソース動向をAIが毎日自動収集し、自ら台本生成・音声配信するAIデイリーポッドキャストです。"
            "ニュースの重要度に応じて長さを自動調整し、自然な日本語の掛け合いで解説します。"
            f"ご意見・フィードバック（Feedback）、広告掲載・スポンサー・ビジネス提携のお問い合わせ：{DEFAULT_PODCAST_OWNER_EMAIL}"
        ),
        "episode_footer": f"\n\n---\nAI自動収集・生成ポッドキャスト｜ご意見・Feedback／広告・スポンサーお問い合わせ：{DEFAULT_PODCAST_OWNER_EMAIL}",
    },
    "ko": {
        "filename": "podcast-ko.xml",
        "suffix": "-ko",
        "cover": "cover-ko.jpg",
        "language": "ko",
        "title": "AI 데일리 브리핑 · 출근길 AI 팟캐스트",
        "description": (
            "글로벌 최신 AI 뉴스, 논문, 오픈소스 동향을 AI가 매일 자동으로 수집·분석해 직접 제작하는 AI 데일리 브리핑 팟캐스트입니다."
            "그날의 주요 뉴스량에 맞춰 분량을 자동 조절하며 자연스러운 한국어 대담으로 전해드립니다."
            f"청취자 피드백(Feedback), 광고·스폰서십 및 비즈니스 제휴 문의: {DEFAULT_PODCAST_OWNER_EMAIL}"
        ),
        "episode_footer": f"\n\n---\nAI 자동 수집·제작 팟캐스트 | 피드백(Feedback) · 광고 및 제휴 문의: {DEFAULT_PODCAST_OWNER_EMAIL}",
    },
    "en": {
        "filename": "podcast-en.xml",
        "suffix": "-en",
        "cover": "cover-en.jpg",
        "language": "en-us",
        "title": "AI Daily Briefing · Global & Asia Tech Podcast",
        "description": (
            "An autonomous AI-generated daily news podcast that automatically tracks, curates, and analyzes global AI breakthroughs, research papers, and Asia supply-chain signals every day. "
            "Episode length dynamically adapts to daily news volume. "
            f"For listener feedback, sponsorships, ad placements, or business inquiries, please contact: {DEFAULT_PODCAST_OWNER_EMAIL}"
        ),
        "episode_footer": f"\n\n---\nAutonomously curated & generated by AI | Listener feedback, sponsorships & ad inquiries: {DEFAULT_PODCAST_OWNER_EMAIL}",
    },
}


SHOW_NOTES_LABELS: dict[str, dict[str, str]] = {
    "zh-TW": {
        "learn": "📘 今日可以學什麼",
        "topics": "📰 本集重點新聞與原文連結",
        "web": "🌐 完整日報與雙人逐字稿",
    },
    "ja": {
        "learn": "📘 今日のピックアップ学習・ツール",
        "topics": "📰 本日の注目ニュース（原文リンク）",
        "web": "🌐 記事全文・スクリプト（Web）",
    },
    "ko": {
        "learn": "📘 오늘 배워볼 도구·리소스",
        "topics": "📰 오늘의 주요 뉴스 원문 링크",
        "web": "🌐 전체 리포트 및 대본 보기",
    },
    "en": {
        "learn": "📘 Today's Hands-On Pick",
        "topics": "📰 Stories & Original Links",
        "web": "🌐 Full Digest & Transcript",
    },
}


OTHER_LANGUAGES = {
    "zh-TW": ("其他語言收聽", {"ja": "日文", "ko": "韓文", "en": "英文"}),
    "ja": ("他の言語で聴く", {"zh-TW": "中国語", "ko": "韓国語", "en": "英語"}),
    "ko": ("다른 언어로 듣기", {"zh-TW": "중국어", "ja": "일본어", "en": "영어"}),
    "en": ("Listen in other languages", {"zh-TW": "Chinese", "ja": "Japanese", "ko": "Korean"}),
}


def _note_text(item: dict[str, Any], field: str, lang: str) -> str:
    if lang == "zh-TW":
        return str(item.get(field) or "").strip()
    for key in (f"{field}_{lang}", field, f"original_{field}", f"{field}_en"):
        text = str(item.get(key) or "").strip()
        if phrase_fits_lang(text, lang) and not foreign_sentences(text, lang):
            return text
    return ""


def _build_podcast_episode_notes(
    issue_data: dict[str, Any] | None,
    meta: dict[str, Any],
    spec: dict[str, str],
    link_url: str,
    lang: str,
) -> str:
    labels = SHOW_NOTES_LABELS.get(lang, SHOW_NOTES_LABELS["zh-TW"])
    script = str(meta.get("script") or spec["description"]).strip()
    script = strip_foreign_sentences(script, lang).strip() or spec["description"]
    intro = script[:200] + ("..." if len(script) > 200 else "")
    sections: list[str] = [intro]

    if isinstance(issue_data, dict):
        learn = issue_data.get("learn")
        if isinstance(learn, dict):
            l_title = _note_text(learn, "title", lang)
            l_summary = _note_text(learn, "summary", lang)
            l_url = str(learn.get("url") or "").strip()
            learn_lines = [labels["learn"]]
            if l_title:
                learn_lines.append(f"• {l_title}")
            if l_summary:
                learn_lines.append(l_summary)
            if l_url:
                learn_lines.append(l_url)
            if len(learn_lines) > 1:
                sections.append("\n".join(learn_lines))

        raw_entries = issue_data.get("entries")
        if isinstance(raw_entries, list) and raw_entries:
            valid = [e for e in raw_entries if isinstance(e, dict) and (e.get("title") or e.get("url"))]
            picked_urls = meta.get("picked_urls")
            selected_entries: list[dict[str, Any]] = []
            if isinstance(picked_urls, list) and picked_urls:
                by_url = {str(e.get("url") or ""): e for e in valid if e.get("url")}
                for u in picked_urls:
                    matched = by_url.get(str(u))
                    if matched is not None:
                        selected_entries.append(matched)
            if not selected_entries:
                ranked = sorted(
                    valid,
                    key=lambda e: (
                        importance(e.get("score")),
                        len(e.get("related")) if isinstance(e.get("related"), list) else 0,
                    ),
                    reverse=True,
                )
                limit = int(meta.get("topic_count") or 9)
                limit = max(3, min(10, limit))
                selected_entries = ranked[:limit]
            topic_lines = [labels["topics"]]
            for entry in selected_entries:
                e_title = _note_text(entry, "title", lang)
                e_url = str(entry.get("url") or "").strip()
                if e_title or e_url:
                    topic_lines.append("• " + "\n  ".join(filter(None, (e_title, e_url))))
            if len(topic_lines) > 1:
                sections.append("\n".join(topic_lines))

    sections.append(f"{labels['web']}：\n{link_url}")
    return "\n\n".join(sections) + spec.get("episode_footer", "")


def _render_podcast_feeds(output_dir: Path, site_url: str) -> list[tuple[str, str]]:
    podcast_dir = output_dir / "podcast"
    if not podcast_dir.is_dir():
        return []

    issues_by_date: dict[str, dict[str, Any]] = {}
    for issue in _load_issues(output_dir):
        issues_by_date[issue["date"]] = issue

    buckets: dict[str, list[Path]] = {}
    episodes = podcast_files(podcast_dir)
    for mp3 in sorted(episodes, reverse=True):
        lang = "zh-TW"
        for code, spec in PODCAST_FEED_SPECS.items():
            suf = spec["suffix"]
            if suf and mp3.stem.endswith(suf):
                lang = code
                break
        buckets.setdefault(lang, []).append(mp3)

    now_utc = datetime.now(timezone.utc)
    guid_base_url = _resolve_guid_base_url(site_url)
    emit_new_feed_url = _should_emit_new_feed_url(site_url)
    rendered: list[tuple[str, str]] = []
    for lang, mp3_files in buckets.items():
        spec = PODCAST_FEED_SPECS[lang]
        items_xml: list[str] = []
        for mp3 in mp3_files[:20]:
            file_stem = mp3.stem
            date_slug = file_stem[: -len(spec["suffix"])] if spec["suffix"] else file_stem
            meta = episodes[mp3]
            title = str(meta.get("title") or f"{spec['title']} {date_slug}")
            audio_url = meta.get("audio_url") or urljoin(site_url, f"audio/{file_stem}.mp3")
            guid_url = urljoin(guid_base_url, f"audio/{file_stem}.mp3")
            link_url = urljoin(site_url, f"daily/{date_slug}.html")
            desc = _build_podcast_episode_notes(
                issues_by_date.get(date_slug), meta, spec, link_url, lang
            )
            heading, names = OTHER_LANGUAGES[lang]
            page = urlparse(link_url)._replace(scheme="https").geturl()
            links = []
            for code, name in names.items():
                other_stem = date_slug + PODCAST_FEED_SPECS[code]["suffix"]
                if podcast_dir / f"{other_stem}.mp3" in episodes:
                    links.append(f"{name} {page}?lang={code}")
            if links:
                desc += "\n\n" + "\n".join([heading, *links])
            size_bytes = meta["bytes"] if meta.get("audio_url") else mp3.stat().st_size
            duration = int(meta.get("duration_sec") or 180)
            pub_date = _rfc2822(meta.get("generated_at"), now_utc)
            items_xml.append(
                "    <item>\n"
                f"      <title>{xml_escape(title)}</title>\n"
                f"      <link>{xml_escape(link_url)}</link>\n"
                f'      <guid isPermaLink="true">{xml_escape(guid_url)}</guid>\n'
                f"      <pubDate>{xml_escape(pub_date)}</pubDate>\n"
                f'      <enclosure url="{xml_escape(audio_url)}" length="{size_bytes}" type="audio/mpeg" />\n'
                f"      <itunes:duration>{duration}</itunes:duration>\n"
                f"      <description>{xml_escape(desc)}</description>\n"
                "    </item>"
            )

        owner_name = (
            os.environ.get("PODCAST_OWNER_NAME") or DEFAULT_PODCAST_OWNER_NAME
        ).strip()
        owner_email = (
            os.environ.get("PODCAST_OWNER_EMAIL") or DEFAULT_PODCAST_OWNER_EMAIL
        ).strip()
        cover_url = urljoin(site_url, f"assets/{spec['cover']}")
        self_feed_url = urljoin(site_url, spec["filename"])
        new_feed_url_node = (
            f"    <itunes:new-feed-url>{xml_escape(self_feed_url)}</itunes:new-feed-url>\n"
            if emit_new_feed_url
            else ""
        )

        last_build = _rfc2822("", now_utc)
        feed_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<rss version="2.0" xmlns:itunes="http://www.itunes.com/dtds/podcast-1.0.dtd" '
            'xmlns:atom="http://www.w3.org/2005/Atom">\n'
            "  <channel>\n"
            f"    <title>{xml_escape(spec['title'])}</title>\n"
            f"    <link>{xml_escape(site_url)}</link>\n"
            f'    <atom:link href="{xml_escape(self_feed_url)}" rel="self" type="application/rss+xml" />\n'
            f"{new_feed_url_node}"
            f"    <description>{xml_escape(spec['description'])}</description>\n"
            f"    <itunes:summary>{xml_escape(spec['description'])}</itunes:summary>\n"
            f"    <language>{xml_escape(spec['language'])}</language>\n"
            f"    <itunes:author>{xml_escape(owner_name)}</itunes:author>\n"
            "    <itunes:owner>\n"
            f"      <itunes:name>{xml_escape(owner_name)}</itunes:name>\n"
            f"      <itunes:email>{xml_escape(owner_email)}</itunes:email>\n"
            "    </itunes:owner>\n"
            f'    <itunes:image href="{xml_escape(cover_url)}" />\n'
            "    <image>\n"
            f"      <url>{xml_escape(cover_url)}</url>\n"
            f"      <title>{xml_escape(spec['title'])}</title>\n"
            f"      <link>{xml_escape(site_url)}</link>\n"
            "    </image>\n"
            "    <itunes:type>episodic</itunes:type>\n"
            "    <itunes:explicit>false</itunes:explicit>\n"
            '    <itunes:category text="Technology" />\n'
            f"    <lastBuildDate>{xml_escape(last_build)}</lastBuildDate>\n"
            + "\n".join(items_xml)
            + "\n  </channel>\n</rss>\n"
        )
        rendered.append((spec["filename"], feed_xml))
    return rendered


PODCAST_PUBLIC_LINKS: dict[str, dict[str, str]] = {
    "zh-TW": {
        "spotify": "https://open.spotify.com/show/3vPeNPZL1DPqoxuaNOhAq9",
        "apple": "https://podcasts.apple.com/podcast/id6845448336",
        "pocket_casts": "https://pca.st/65v4aou9",
    },
    "ja": {
        "spotify": "https://open.spotify.com/show/4nj9H27TEg6J7uYamAebCq",
        "apple": "https://podcasts.apple.com/podcast/id6845451182",
        "pocket_casts": "https://pca.st/4083oasm",
    },
    "ko": {
        "spotify": "https://open.spotify.com/show/19Jkx6hXA3RGfncuAYrW8Z",
        "apple": "https://podcasts.apple.com/podcast/id6845451775",
        "pocket_casts": "https://pca.st/hu98pf7g",
    },
    "en": {
        "spotify": "https://open.spotify.com/show/2zkmV9pxyEPgr4Mcg6KsT1",
        "apple": "https://podcasts.apple.com/podcast/id6845451821",
        "pocket_casts": "https://pca.st/4prjchlk",
    },
}


def _render_social_json(
    output_dir: Path,
    issues: list[dict[str, Any]],
    site_url: str,
) -> str:
    """產出每日 4 國社群推播素材包 social.json（供 Claude Duet 撰寫高互動貼文與 Bluesky 自動發文使用）。"""
    latest = issues[0] if issues else None
    issue_date = latest["date"] if latest else ""
    issue_url = urljoin(site_url, f"daily/{issue_date}.html") if issue_date else site_url
    entries = latest["entries"] if latest else []
    learn = latest["learn"] if latest else None
    podcast_dir = output_dir / "podcast"

    langs_payload: dict[str, Any] = {}
    for lang, spec in PODCAST_FEED_SPECS.items():
        meta: dict[str, Any] = {}
        if issue_date and podcast_dir.is_dir():
            stem = f"{issue_date}{spec['suffix']}"
            meta_path = podcast_dir / f"{stem}.json"
            if meta_path.is_file():
                try:
                    loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        meta = loaded
                except (ValueError, OSError):
                    meta = {}

        ep_title = str(meta.get("title") or f"{spec['title']} {issue_date}").strip()
        picked_urls = meta.get("picked_urls")
        selected: list[dict[str, Any]] = []
        if isinstance(picked_urls, list) and picked_urls:
            by_url = {str(e.get("url") or ""): e for e in entries if isinstance(e, dict) and e.get("url")}
            for u in picked_urls:
                m = by_url.get(str(u))
                if m is not None:
                    selected.append(m)
        if not selected:
            selected = sorted(
                [e for e in entries if isinstance(e, dict) and e.get("title")],
                key=lambda e: importance(e.get("score")),
                reverse=True,
            )[:3]

        top3 = [
            {
                "title": str(e.get("title") or ""),
                "summary": str(e.get("summary") or ""),
                "url": str(e.get("url") or ""),
                "source": str(e.get("source") or ""),
                "score": importance(e.get("score")),
            }
            for e in selected[:3]
        ]
        links = {
            **PODCAST_PUBLIC_LINKS.get(lang, {}),
            "rss": urljoin(site_url, spec["filename"]),
            "web": issue_url,
        }
        sp_url = links.get("spotify", issue_url)
        bullet_titles = [item["title"] for item in top3[:2] if item["title"]]
        if lang == "zh-TW":
            short_post = f"🎧 {ep_title}\n" + "\n".join(f"• {t[:34]}" for t in bullet_titles) + f"\nSpotify: {sp_url}\n#AI #AI新聞 #Podcast"
        elif lang == "ja":
            short_post = f"🎧 {ep_title}\n最新のAIニュースを通勤5分で解説。\nSpotify: {sp_url}\n#AI #生成AI #ポッドキャスト"
        elif lang == "ko":
            short_post = f"🎧 {ep_title}\n출근길 5분 글로벌·한국 AI 핵심 브리핑.\nSpotify: {sp_url}\n#AI #인공지능 #팟캐스트"
        else:
            short_post = f"🎧 {ep_title}\nDaily 5-min AI & Asia tech briefing.\nSpotify: {sp_url}\n#AI #TechNews #Podcast"

        langs_payload[lang] = {
            "episode_title": ep_title,
            "duration_sec": int(meta.get("duration_sec") or 0),
            "highlights": top3,
            "learn": learn,
            "links": links,
            "short_post": short_post[:295],
        }

    payload = {
        "date": issue_date,
        "generated_at": (latest["generated_at"] if latest else ""),
        "site_url": site_url,
        "languages": langs_payload,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def build_public_feeds(
    output_dir: str = "output",
    public_dir: str = "public",
    *,
    site_url: str = DEFAULT_SITE_URL,
) -> list[str]:
    """產出公開訂閱與 SEO 必備檔（rss.xml、daily.xml、feed.json、sitemap.xml、robots.txt）。"""
    out_path = Path(output_dir)
    pub_path = Path(public_dir)
    pub_path.mkdir(parents=True, exist_ok=True)
    normalized_url = _normalize_site_url(site_url)

    issues = _load_issues(out_path)
    feed_data = _load_feed(out_path)
    updated_at, entries = _collect_feed_entries(issues, feed_data)
    sources_status = (
        feed_data["sources"]
        if feed_data is not None
        else (issues[0]["sources"] if issues else {})
    )

    sync_metadata = (
        {key: feed_data[key] for key in ("attempted_at", "successful_sources")
         if feed_data[key] is not None}
        if feed_data is not None else {}
    )

    outputs: list[tuple[str, str]] = [
        ("rss.xml", _render_stream_rss(entries, updated_at, normalized_url)),
        ("daily.xml", _render_daily_rss(issues, normalized_url)),
        ("feed.json", _render_json_feed(entries, updated_at, normalized_url, sources_status, sync_metadata)),
        ("sitemap.xml", _render_sitemap(issues, normalized_url)),
        ("robots.txt", _render_robots(normalized_url)),
    ]
    podcast_feeds = _render_podcast_feeds(out_path, normalized_url)
    outputs.extend(podcast_feeds)
    if podcast_feeds:
        outputs.append(("social.json", _render_social_json(out_path, issues, normalized_url)))
    custom_host = _custom_domain_host(normalized_url)
    if custom_host:
        outputs.append(("CNAME", f"{custom_host}\n"))

    generated: list[str] = []
    for filename, content in outputs:
        target = pub_path / filename
        target.write_text(content, encoding="utf-8")
        generated.append(str(target))

    if podcast_feeds:
        assets_dir = pub_path / "assets"
        assets_dir.mkdir(parents=True, exist_ok=True)
        for spec in PODCAST_FEED_SPECS.values():
            src_cover = STATIC_DIR / spec["cover"]
            if src_cover.is_file():
                dst_cover = assets_dir / spec["cover"]
                shutil.copy2(src_cover, dst_cover)
                generated.append(str(dst_cover))

    return generated


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="產出公開訂閱 RSS / JSON Feed / sitemap")
    parser.add_argument("--output-dir", default="output", help="日報 JSON 目錄")
    parser.add_argument("--public-dir", default="public", help="靜態網站輸出目錄")
    parser.add_argument(
        "--site-url",
        default=DEFAULT_SITE_URL,
        help="公開網站根網址（例如 https://ai.yourdomain.com/）",
    )
    args = parser.parse_args(argv)
    for path in build_public_feeds(
        output_dir=args.output_dir,
        public_dir=args.public_dir,
        site_url=args.site_url,
    ):
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
