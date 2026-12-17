"""10 種網頁風格互動挑選實驗室建置器：讀取真實日報與快訊資料，產出 public/themes.html。"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import html
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from core.score import importance

TAIPEI_TZ = timezone(timedelta(hours=8))
STATIC_DIR = Path(__file__).resolve().parent / "static"

THEMES: list[dict[str, str]] = [
    {
        "id": "editorial",
        "code": "01",
        "name": "編輯部報紙風",
        "en": "Editorial Paper",
        "swatch": "#9f1239",
        "vibe": "暖米白紙感、襯線大標題與細黑報紙分隔線，權威媒體訂閱質感。",
        "audience": "深度讀者、決策者、晨間電子報受眾",
        "pick": "⭐ 強烈推薦保留（日間旗艦）",
    },
    {
        "id": "terminal",
        "code": "02",
        "name": "金融終端快訊",
        "en": "Bloomberg Terminal",
        "swatch": "#f59e0b",
        "vibe": "純黑高密度資訊流、等寬時間戳與琥珀金訊號燈，一眼掃完即時行情。",
        "audience": "AI 重度追蹤者、投資人、量化／工程師",
        "pick": "⭐ 強烈推薦保留（快訊神器）",
    },
    {
        "id": "minimal",
        "code": "03",
        "name": "蘋果極簡白",
        "en": "Apple Minimal",
        "swatch": "#0071e3",
        "vibe": "純淨白灰層次、大留白與柔和圓角卡片，最耐看、零視覺疲勞。",
        "audience": "全大眾訂閱者、上班族、手機閱讀",
        "pick": "⭐ 強烈推薦保留（預設主站）",
    },
    {
        "id": "aurora",
        "code": "04",
        "name": "賽博霓虹極光",
        "en": "Cyber Aurora",
        "swatch": "#22d3ee",
        "vibe": "深邃黑底搭配紫青極光光暈與玻璃感卡片，鮮明 AI 科技未來感。",
        "audience": "開發者、AI 創業者、科技發燒友",
        "pick": "👍 推薦保留（科技感深色）",
    },
    {
        "id": "swiss",
        "code": "05",
        "name": "瑞士國際網格",
        "en": "Swiss Grid",
        "swatch": "#e11d48",
        "vibe": "0px 銳利直角、粗黑框線、國際紅黑白對比與超大編號，雜誌辨識度高。",
        "audience": "設計師、品牌主理人、重視獨特識別度",
        "pick": "特色備選（強烈品牌個性）",
    },
    {
        "id": "sage",
        "code": "06",
        "name": "森林護眼筆記",
        "en": "Zen Sage",
        "swatch": "#2d6a4f",
        "vibe": "柔和鼠尾草綠配亞麻紙感，低藍光不刺眼，適合每天早上沉靜讀報。",
        "audience": "長期閱讀者、知識工作者、護眼需求",
        "pick": "👍 推薦保留（溫和護眼）",
    },
    {
        "id": "tokyo",
        "code": "07",
        "name": "日系清透情報誌",
        "en": "Tokyo Magazine",
        "swatch": "#3b5bdb",
        "vibe": "清爽靛青點綴、寬鬆字距與左側細豎條，兼具現代俐落與日系精緻感。",
        "audience": "亞洲讀者、設計／產品經理、大眾媒體",
        "pick": "👍 推薦保留（清爽高質感）",
    },
    {
        "id": "eink",
        "code": "08",
        "name": "復古電子紙",
        "en": "Kindle E-Ink",
        "swatch": "#57554f",
        "vibe": "純灰階零干擾墨水屏質感與聚焦版寬，像拿著電子書專心看日報。",
        "audience": "極簡閱讀派、平板／電子書閱讀器用戶",
        "pick": "特色備選（專注閱讀模式）",
    },
    {
        "id": "brutal",
        "code": "09",
        "name": "新粗獷波普風",
        "en": "Neo-Brutalism",
        "swatch": "#eab308",
        "vibe": "奶油黃底、粗黑實線與硬派位移陰影，活潑吸睛、社群截圖記憶點爆表。",
        "audience": "年輕族群、Threads／IG 分享導流",
        "pick": "特色備選（社群分享吸睛）",
    },
    {
        "id": "midnight",
        "code": "10",
        "name": "暮光午夜藍",
        "en": "Midnight Executive",
        "swatch": "#fb923c",
        "vibe": "深靛藍夜色搭珊瑚橘與天藍重點，頂級 SaaS／付費訂閱專刊的穩重高級感。",
        "audience": "企業主管、付費會員制、夜間閱讀",
        "pick": "⭐ 強烈推薦保留（夜間旗艦）",
    },
]


def _esc(value: Any) -> str:
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def _safe_href(url: Any) -> str:
    raw = str(url or "").strip()
    if urlsplit(raw).scheme.lower() in {"http", "https"}:
        return _esc(raw)
    return "#"


def _fmt_clock(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return "--:--"
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return "--:--"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(TAIPEI_TZ).strftime("%m-%d %H:%M")


def _load_preview_data(output_dir: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    issue_data: dict[str, Any] = {
        "date": "2026-12-10",
        "entries": [],
        "top_urls": [],
        "keywords": ["Agent", "OpenAI", "Gemini", "開源模型", "NVIDIA"],
        "sources": {},
    }
    if output_dir.exists():
        json_files = sorted(
            [p for p in output_dir.glob("*.json") if p.name != "feed.json"],
            reverse=True,
        )
        if json_files:
            loaded = json.loads(json_files[0].read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                issue_data = loaded

    feed_entries: list[dict[str, Any]] = []
    feed_path = output_dir / "feed" / "feed.json"
    if feed_path.is_file():
        loaded_feed = json.loads(feed_path.read_text(encoding="utf-8"))
        if isinstance(loaded_feed, dict) and isinstance(loaded_feed.get("entries"), list):
            feed_entries = loaded_feed["entries"][:14]

    if not feed_entries and isinstance(issue_data.get("entries"), list):
        feed_entries = sorted(
            (e for e in issue_data["entries"] if isinstance(e, dict)),
            key=lambda e: importance(e.get("score")),
            reverse=True,
        )[:12]

    return issue_data, feed_entries


def _pick_top_entries(issue_data: dict[str, Any], fallback_entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    raw_entries = issue_data.get("entries") if isinstance(issue_data.get("entries"), list) else []
    entries = sorted(
        (e for e in raw_entries if isinstance(e, dict)),
        key=lambda e: importance(e.get("score")),
        reverse=True,
    )
    fallback_sorted = sorted(
        (e for e in fallback_entries if isinstance(e, dict)),
        key=lambda e: importance(e.get("score")),
        reverse=True,
    )
    has_scored = any(importance(e.get("score")) > 0 for e in entries + fallback_sorted)
    top_urls = issue_data.get("top_urls") if isinstance(issue_data.get("top_urls"), list) else []
    picked: list[dict[str, Any]] = []
    seen: set[str] = set()
    for url in top_urls:
        for e in entries:
            if str(e.get("url") or "") == str(url) and str(url) not in seen:
                if has_scored and importance(e.get("score")) == 0:
                    break
                picked.append(e)
                seen.add(str(url))
                break
        if len(picked) >= 3:
            break
    for e in entries + fallback_sorted:
        u = str(e.get("url") or "")
        if u not in seen:
            picked.append(e)
            seen.add(u)
        if len(picked) >= 3:
            break
    picked.sort(key=lambda e: importance(e.get("score")), reverse=True)
    return picked[:3]


def build_theme_showcase(output_dir: str = "output", public_dir: str = "public") -> list[str]:
    """建置 10 種風格互動挑選頁（public/themes.html 與 public/assets/themes.css）。"""
    out_path = Path(output_dir)
    pub_path = Path(public_dir)
    assets_dir = pub_path / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    css_dst = assets_dir / "themes.css"
    css_dst.write_text((STATIC_DIR / "themes.css").read_text(encoding="utf-8"), encoding="utf-8")

    issue_data, feed_entries = _load_preview_data(out_path)
    top_entries = _pick_top_entries(issue_data, feed_entries)
    issue_date = str(issue_data.get("date") or "2026-12-10")
    all_entries_count = len(feed_entries)
    daily_count = len(issue_data.get("entries") or [])
    keywords = issue_data.get("keywords") or ["AI Agent", "Gemini", "OpenAI", "GitHub AI", "開源模型"]

    pills_html: list[str] = []
    compare_cards_html: list[str] = []
    for idx, t in enumerate(THEMES):
        active_cls = " is-active" if idx == 0 else ""
        pills_html.append(
            f'<button type="button" class="theme-pill{active_cls}" data-pick-theme="{t["id"]}">'
            f'<span class="theme-swatch" style="background:{t["swatch"]}"></span>'
            f'{t["code"]} {t["name"]}'
            f'<span class="pill-heart">♥</span>'
            "</button>"
        )
        compare_cards_html.append(
            f'<div class="compare-card" data-pick-theme="{t["id"]}">'
            '<div class="compare-card-head">'
            f'<span class="compare-name">{t["code"]} · {t["name"]}</span>'
            f'<span class="theme-swatch" style="background:{t["swatch"]};width:14px;height:14px;"></span>'
            "</div>"
            f'<p class="compare-vibe">{_esc(t["vibe"])}</p>'
            '<div class="compare-tags">'
            f'<span>{_esc(t["pick"])}</span>'
            "</div>"
            "</div>"
        )

    top_cards_html: list[str] = []
    for idx, entry in enumerate(top_entries, start=1):
        href = _safe_href(entry.get("url"))
        score = importance(entry.get("score"))
        score_html = f'            <span class="p-score">{score}/10</span>\n' if score > 0 else ""
        cat = str(entry.get("category") or "重點")
        src = str(entry.get("source") or "").replace("rss:", "")
        top_cards_html.append(
            '        <article class="p-card">\n'
            '          <div class="p-card-meta">\n'
            f'            <span class="p-rank">0{idx}</span>\n'
            f'            <span class="p-badge">{_esc(cat)}</span>\n'
            f"{score_html}"
            "          </div>\n"
            f'          <h3 class="p-card-title"><a href="{href}" target="_blank" rel="noopener">{_esc(entry.get("title"))}</a></h3>\n'
            f'          <p class="p-card-summary">{_esc(entry.get("summary"))}</p>\n'
            '          <div class="p-card-foot">\n'
            f'            <span>{_esc(src)}</span>\n'
            f'            <a href="{href}" target="_blank" rel="noopener">閱讀原文 ↗</a>\n'
            "          </div>\n"
            "        </article>"
        )

    stream_items_html: list[str] = []
    for entry in feed_entries[:12]:
        href = _safe_href(entry.get("url"))
        score = importance(entry.get("score"))
        hot_cls = " is-hot" if score >= 8 else ""
        cat = str(entry.get("category") or "產業")
        src = str(entry.get("source") or "").replace("rss:", "")
        clock = _fmt_clock(entry.get("published_at"))
        hot_badge = '<span class="p-score">⚡ 重點</span>' if score >= 8 else ""
        stream_items_html.append(
            f'        <article class="p-stream-item{hot_cls}">\n'
            '          <div class="p-stream-meta">\n'
            f'            <span class="p-stream-time">{_esc(clock)}</span>\n'
            f'            <span class="p-badge">{_esc(cat)}</span>\n'
            f'            <span>{_esc(src)}</span>\n'
            f"            {hot_badge}\n"
            "          </div>\n"
            f'          <h4 class="p-stream-title"><a href="{href}" target="_blank" rel="noopener">{_esc(entry.get("title"))}</a></h4>\n'
            f'          <p class="p-stream-desc">{_esc(entry.get("summary"))}</p>\n'
            "        </article>"
        )

    kw_html = "".join(f'<span class="p-kw">#{_esc(k)}</span>' for k in keywords[:10])
    themes_json = json.dumps(THEMES, ensure_ascii=False).replace("</", "<\\/")

    page_html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>10 種網頁風格挑選實驗室 · AI 每日日報</title>
  <link rel="stylesheet" href="assets/themes.css">
</head>
<body>
  <div class="studio-bar" role="region" aria-label="風格挑選控制器">
    <div class="studio-bar-inner">
      <div class="studio-top">
        <div class="studio-brand">
          <span class="studio-title">🎨 AI 每日日報 · 10 種風格挑選室</span>
          <span class="studio-hint">點擊或按鍵盤 1–9 / 0 瞬間切換預覽</span>
        </div>
        <div class="studio-actions">
          <button type="button" class="studio-btn is-active" data-mode="daily">☀️ 看日報排版</button>
          <button type="button" class="studio-btn" data-mode="feed">⚡ 看快訊排版</button>
          <button type="button" id="keeper-toggle" class="studio-btn">♡ 標記留下這個風格</button>
          <button type="button" id="copy-keepers" class="studio-btn">📋 複製我的保留清單 (0)</button>
          <a class="studio-btn" href="index.html">← 回正式首頁</a>
        </div>
      </div>
      <div class="studio-pills" role="tablist" aria-label="10 種設計風格">
        {"".join(pills_html)}
      </div>
      <div class="studio-meta-bar">
        <div class="studio-meta-text">
          <strong id="meta-title">01 · 編輯部報紙風（Editorial Paper）</strong>
          <span id="meta-vibe"></span>
          <span id="meta-audience" style="color:#94a3b8;"></span>
        </div>
        <span id="meta-pick" class="studio-recommend-tag"></span>
      </div>
    </div>
  </div>

  <div id="preview-canvas" class="preview-canvas" data-style="editorial">
    <header class="p-header">
      <div class="p-container p-header-inner">
        <div class="p-brand">
          <span class="p-brand-dot" aria-hidden="true"></span>
          <span>AI 每日日報</span>
        </div>
        <nav class="p-nav" aria-label="預覽導覽">
          <button type="button" class="p-nav-item is-active" data-mode="daily">今日日報</button>
          <button type="button" class="p-nav-item" data-mode="feed">即時快訊</button>
          <button type="button" class="p-nav-item" onclick="document.getElementById('compare-all').scrollIntoView({{behavior:'smooth'}})">10 風格總覽</button>
          <button type="button" class="p-sub-btn" onclick="window.open('rss.xml','_blank')">🔔 訂閱 RSS</button>
        </nav>
      </div>
    </header>

    <main class="p-container">
      <section class="p-hero">
        <div class="p-kicker">AI DAILY BRIEFING · {_esc(issue_date)} · 26 個全球 AI 來源即時聚合</div>
        <h1 class="p-hero-title">每天 3 分鐘，掌握全球 AI 最前線</h1>
        <p class="p-hero-sub">整合 OpenAI、DeepMind、NVIDIA、Meta、GitHub AI、Hugging Face 論文與台灣科技媒體，每 30 分鐘自動增量更新並支援 RSS／Email 訂閱。</p>
        <div class="p-stats">
          <div class="p-stat"><span class="p-stat-num">26</span><span class="p-stat-label">活躍 AI 資訊來源</span></div>
          <div class="p-stat"><span class="p-stat-num">199</span><span class="p-stat-label">近 72 小時即時快訊</span></div>
          <div class="p-stat"><span class="p-stat-num">{daily_count or all_entries_count}</span><span class="p-stat-label">本期精選新聞</span></div>
          <div class="p-stat"><span class="p-stat-num">07:00</span><span class="p-stat-label">每日台灣時間出刊</span></div>
        </div>
      </section>

      <div id="view-daily">
        <section class="p-section">
          <div class="p-sec-head">
            <h2 class="p-sec-title">今日三大重點</h2>
            <span class="p-sec-note">依重要度精選 · 真實即時資料預覽</span>
          </div>
          <div class="p-top-grid">
{"\n".join(top_cards_html)}
          </div>
        </section>

        <section class="p-split">
          <div class="p-panel">
            <div class="p-sec-head">
              <h2 class="p-sec-title">今日趨勢關鍵字</h2>
            </div>
            <div class="p-kw-wrap">{kw_html}</div>
          </div>
          <div class="p-subscribe-box">
            <div>
              <div class="p-kicker" style="margin-bottom:4px;">FREE NEWSLETTER &amp; RSS</div>
              <h3 style="margin:0 0 6px;font-family:var(--p-font-display);">每天早上 07:00 準時收到 AI 日報</h3>
              <p style="margin:0;font-size:13px;color:var(--p-text-secondary);">支援 RSS 2.0、JSON Feed 1.1 與 Buttondown／Follow.it 自動轉寄 Email 電子報，完全免費。</p>
            </div>
            <div class="p-subscribe-row">
              <input class="p-input" type="email" placeholder="your@email.com（示意輸入框，正式版可接 Buttondown）" aria-label="訂閱信箱示意">
              <button type="button" class="p-sub-btn" onclick="window.open('daily.xml','_blank')">訂閱日報</button>
            </div>
          </div>
        </section>
      </div>

      <section id="view-feed" class="p-section">
        <div class="p-sec-head">
          <h2 class="p-sec-title">最新 AI 即時快訊時間軸</h2>
          <span class="p-sec-note">真實 26 來源最新 12 則預覽 · 標紅線為高分重點</span>
        </div>
        <div class="p-stream">
{"\n".join(stream_items_html)}
        </div>
      </section>

      <section id="compare-all" class="compare-section">
        <div class="p-sec-head">
          <h2 class="p-sec-title">10 種風格快速比較卡（點擊卡片直接切換）</h2>
          <span class="p-sec-note">建議最終保留 2–4 種互補風格供訂閱者自由切換</span>
        </div>
        <div class="compare-grid">
          {"".join(compare_cards_html)}
        </div>
      </section>
    </main>
  </div>

  <div id="studio-toast" class="studio-toast" role="status" aria-live="polite"></div>

  <script>
  (function () {{
    var THEMES = {themes_json};
    var STORAGE_KEEPERS = "ai_daily_theme_keepers";
    var STORAGE_CURRENT = "ai_daily_theme_preview";
    var canvas = document.getElementById("preview-canvas");
    var metaTitle = document.getElementById("meta-title");
    var metaVibe = document.getElementById("meta-vibe");
    var metaAudience = document.getElementById("meta-audience");
    var metaPick = document.getElementById("meta-pick");
    var keeperToggle = document.getElementById("keeper-toggle");
    var copyKeepersBtn = document.getElementById("copy-keepers");
    var viewDaily = document.getElementById("view-daily");
    var viewFeed = document.getElementById("view-feed");
    var toastEl = document.getElementById("studio-toast");
    var toastTimer = null;

    var currentId = "editorial";
    var keepers = [];
    try {{
      var savedK = JSON.parse(localStorage.getItem(STORAGE_KEEPERS) || "[]");
      if (Array.isArray(savedK)) keepers = savedK;
      var savedCur = localStorage.getItem(STORAGE_CURRENT);
      if (savedCur) currentId = savedCur;
    }} catch (_e) {{}}

    function showToast(msg) {{
      toastEl.textContent = msg;
      toastEl.classList.add("is-visible");
      if (toastTimer) clearTimeout(toastTimer);
      toastTimer = setTimeout(function () {{ toastEl.classList.remove("is-visible"); }}, 2200);
    }}

    function findTheme(id) {{
      for (var i = 0; i < THEMES.length; i++) {{
        if (THEMES[i].id === id) return THEMES[i];
      }}
      return THEMES[0];
    }}

    function syncKeepersUI() {{
      var liked = keepers.indexOf(currentId) !== -1;
      keeperToggle.classList.toggle("is-liked", liked);
      keeperToggle.textContent = liked ? "♥ 已標記保留" : "♡ 標記留下這個風格";
      copyKeepersBtn.textContent = "📋 複製我的保留清單 (" + keepers.length + ")";
      var pills = document.querySelectorAll(".theme-pill");
      for (var i = 0; i < pills.length; i++) {{
        var pid = pills[i].getAttribute("data-pick-theme");
        pills[i].classList.toggle("is-keeper", keepers.indexOf(pid) !== -1);
      }}
    }}

    function applyTheme(id) {{
      var t = findTheme(id);
      currentId = t.id;
      canvas.setAttribute("data-style", t.id);
      metaTitle.textContent = t.code + " · " + t.name + "（" + t.en + "）";
      metaVibe.textContent = t.vibe;
      metaAudience.textContent = "適合：" + t.audience;
      metaPick.textContent = t.pick;

      var allTargets = document.querySelectorAll("[data-pick-theme]");
      for (var i = 0; i < allTargets.length; i++) {{
        var match = allTargets[i].getAttribute("data-pick-theme") === t.id;
        allTargets[i].classList.toggle("is-active", match);
        allTargets[i].classList.toggle("is-current", match);
      }}
      try {{ localStorage.setItem(STORAGE_CURRENT, t.id); }} catch (_e) {{}}
      syncKeepersUI();
    }}

    function applyMode(mode) {{
      if (mode === "feed") {{
        viewDaily.classList.add("is-hidden");
        viewFeed.classList.remove("is-hidden");
      }} else {{
        viewDaily.classList.remove("is-hidden");
        viewFeed.classList.remove("is-hidden");
      }}
      var modeBtns = document.querySelectorAll("[data-mode]");
      for (var i = 0; i < modeBtns.length; i++) {{
        modeBtns[i].classList.toggle("is-active", modeBtns[i].getAttribute("data-mode") === mode);
      }}
    }}

    document.addEventListener("click", function (ev) {{
      var pickEl = ev.target.closest && ev.target.closest("[data-pick-theme]");
      if (pickEl) {{
        applyTheme(pickEl.getAttribute("data-pick-theme"));
        return;
      }}
      var modeEl = ev.target.closest && ev.target.closest("[data-mode]");
      if (modeEl) {{
        applyMode(modeEl.getAttribute("data-mode"));
      }}
    }});

    keeperToggle.addEventListener("click", function () {{
      var idx = keepers.indexOf(currentId);
      if (idx === -1) {{
        keepers.push(currentId);
        showToast("已加入保留清單：" + findTheme(currentId).name);
      }} else {{
        keepers.splice(idx, 1);
        showToast("已移出保留清單");
      }}
      try {{ localStorage.setItem(STORAGE_KEEPERS, JSON.stringify(keepers)); }} catch (_e) {{}}
      syncKeepersUI();
    }});

    copyKeepersBtn.addEventListener("click", function () {{
      if (keepers.length === 0) {{
        showToast("請先按「♡ 標記留下這個風格」挑選喜歡的設計");
        return;
      }}
      var names = keepers.map(function (id) {{
        var t = findTheme(id);
        return t.code + " " + t.name + " (" + t.id + ")";
      }});
      var text = "我想保留這幾個風格：" + names.join("、");
      if (navigator.clipboard && navigator.clipboard.writeText) {{
        navigator.clipboard.writeText(text).then(function () {{
          showToast("已複製：" + text);
        }});
      }} else {{
        showToast(text);
      }}
    }});

    document.addEventListener("keydown", function (ev) {{
      if (ev.target && (ev.target.tagName === "INPUT" || ev.target.tagName === "TEXTAREA")) return;
      if (ev.key >= "1" && ev.key <= "9") {{
        var idx = parseInt(ev.key, 10) - 1;
        if (THEMES[idx]) applyTheme(THEMES[idx].id);
      }} else if (ev.key === "0") {{
        applyTheme(THEMES[9].id);
      }}
    }});

    applyTheme(currentId);
    applyMode("daily");
  }})();
  </script>
</body>
</html>
"""
    html_dst = pub_path / "themes.html"
    html_dst.write_text(page_html, encoding="utf-8")
    return [str(css_dst), str(html_dst)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="建置 10 種風格挑選實驗室頁面")
    parser.add_argument("--output-dir", default="output")
    parser.add_argument("--public-dir", default="public")
    args = parser.parse_args(argv)
    for path in build_theme_showcase(args.output_dir, args.public_dir):
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
