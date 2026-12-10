"""靜態網站建置器測試（對應 docs/介面規格-第3輪.md E 節）。"""

import ast
import json
from pathlib import Path
import subprocess
import sys

from site_builder.build import build_site

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FIXTURES_DIR = PROJECT_ROOT / "tests" / "fixtures" / "site"


def test_build_site_generated_files_and_latest_index(tmp_path):
    """驗證產生的檔案清單正確，且 index.html 對應最新一期日報與所有必備區塊。"""
    pub_dir = tmp_path / "public"
    generated = build_site(str(FIXTURES_DIR), str(pub_dir))

    generated_rel = {
        Path(path).relative_to(pub_dir).as_posix() for path in generated
    }
    expected_rel = {
        "index.html",
        "feed.html",
        "archive.html",
        "daily/2026-12-08.html",
        "daily/2026-12-09.html",
        "assets/style.css",
        "assets/app.js",
    }
    assert generated_rel == expected_rel
    for rel_path in expected_rel:
        assert (pub_dir / rel_path).is_file()

    index_html = (pub_dir / "index.html").read_text(encoding="utf-8")
    assert "AI 每日日報 2026-12-09" in index_html
    assert "今日三大重點" in index_html
    assert "其他消息" in index_html
    assert "今日關鍵字" in index_html
    assert "今天可以學什麼" in index_html
    assert "The Verge AI" in index_html
    assert "503 Service Unavailable" in index_html
    assert 'target="_blank" rel="noopener"' in index_html

    # 舊期數標題不應作為首頁主標
    assert "<title>AI 每日日報 2026-12-09</title>" in index_html
    assert "AI 每日日報 2026-12-08" not in index_html


def test_every_entry_url_appears_in_daily_and_feed_pages(tmp_path):
    """每個 entry 的 url 都必須出現在對應的日報頁、最新首頁與快訊頁。"""
    pub_dir = tmp_path / "public"
    build_site(str(FIXTURES_DIR), str(pub_dir))

    index_html = (pub_dir / "index.html").read_text(encoding="utf-8")
    feed_html = (pub_dir / "feed.html").read_text(encoding="utf-8")

    for fixture_file in sorted(FIXTURES_DIR.glob("*.json")):
        data = json.loads(fixture_file.read_text(encoding="utf-8"))
        daily_html = (pub_dir / "daily" / f'{data["date"]}.html').read_text(
            encoding="utf-8"
        )
        for entry in data["entries"]:
            url = entry["url"]
            assert url in daily_html
            assert url in feed_html
            if data["date"] == "2026-12-09":
                assert url in index_html


def test_feed_ordered_by_published_at_descending(tmp_path):
    """快訊頁依 published_at 新到舊排列，且包含分類篩選與個人化追蹤控制項。"""
    pub_dir = tmp_path / "public"
    build_site(str(FIXTURES_DIR), str(pub_dir))

    feed_html = (pub_dir / "feed.html").read_text(encoding="utf-8")

    expected_order = [
        "https://openai.com/index/reasoning-agent-preview",   # 2026-12-08T21:10Z
        "https://news.ycombinator.com/item?id=42990112",      # 2026-12-08T19:25Z
        "https://blogs.nvidia.com/blog/inference-engine-fp4", # 2026-12-08T18:40Z
        "https://deepmind.google/discover/blog/world-model-robotics",  # 15:00Z
        "https://techcrunch.com/2026/12/08/offline-coding-cli",        # 14:05Z
        "https://www.ithome.com.tw/news/169912",              # 2026-12-08T11:30Z
        "https://mistral.ai/news/codestral-next",             # 2026-12-07T20:30Z
        "https://huggingface.co/blog/agent-eval-lite",        # 2026-12-07T16:15Z
        "https://huggingface.co/papers/2612.01024",           # 2026-12-07T12:00Z
        "https://www.ithome.com.tw/news/169801",              # 2026-12-07T09:45Z
    ]
    positions = [feed_html.index(url) for url in expected_order]
    assert positions == sorted(positions)

    for category in ("新模型", "開發工具", "研究", "產業", "應用"):
        assert f'data-filter-category="{category}"' in feed_html
    assert "我追蹤的關鍵字" in feed_html
    assert "只看追蹤的" in feed_html


def test_archive_ordered_newest_to_oldest(tmp_path):
    """歷史頁所有期數由新到舊排列。"""
    pub_dir = tmp_path / "public"
    build_site(str(FIXTURES_DIR), str(pub_dir))

    archive_html = (pub_dir / "archive.html").read_text(encoding="utf-8")
    pos_new = archive_html.index("daily/2026-12-09.html")
    pos_old = archive_html.index("daily/2026-12-08.html")
    assert pos_new < pos_old


def test_html_escaping_blocks_script_injection(tmp_path):
    """摘要、標題、關鍵字或來源錯誤含 <script> 時必須被完整跳脫。"""
    out_dir = tmp_path / "output"
    pub_dir = tmp_path / "public"
    out_dir.mkdir()

    payload = {
        "date": "2026-12-10",
        "generated_at": "2026-12-10T07:00:00+08:00",
        "entries": [
            {
                "title": '標題 <script>alert("t")</script>',
                "summary": "摘要含惡意腳本 <script>alert(1)</script> 與 <img src=x onerror=alert(2)>",
                "url": "https://example.com/safe-news",
                "category": "新模型",
                "score": 9,
                "source": "rss:openai",
                "published_at": "2026-12-10T01:00:00+00:00",
                "keywords": ["<b>kw</b>"],
            }
        ],
        "top_urls": ["https://example.com/safe-news"],
        "keywords": ["<script>kw</script>"],
        "learn": {
            "title": "學習 <script>learn</script>",
            "summary": "步驟 <script>x</script>",
            "url": "https://example.com/safe-news",
            "category": "新模型",
            "score": 9,
        },
        "sources": {
            "openai": {"count": 1, "error": "<script>err</script>"},
        },
    }
    (out_dir / "2026-12-10.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )

    build_site(str(out_dir), str(pub_dir))

    for page_name in ("index.html", "feed.html", "archive.html", "daily/2026-12-10.html"):
        content = (pub_dir / page_name).read_text(encoding="utf-8")
        assert "<script>alert" not in content
        assert "<script>kw" not in content
        assert "<script>err" not in content
        assert "<img src=x" not in content

    index_html = (pub_dir / "index.html").read_text(encoding="utf-8")
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in index_html
    assert "&lt;script&gt;err&lt;/script&gt;" in index_html


def test_feed_limits_to_recent_three_issues(tmp_path):
    """快訊頁只納入最近 3 期 entries，第 4 期最舊的不應出現。"""
    out_dir = tmp_path / "output"
    pub_dir = tmp_path / "public"
    out_dir.mkdir()

    for day in ("2026-12-06", "2026-12-07", "2026-12-08", "2026-12-09"):
        issue = {
            "date": day,
            "generated_at": f"{day}T07:00:00+08:00",
            "entries": [
                {
                    "title": f"新聞 {day}",
                    "summary": f"摘要 {day}",
                    "url": f"https://example.com/{day}",
                    "category": "產業",
                    "score": 6,
                    "source": "hn",
                    "published_at": f"{day}T01:00:00+00:00",
                    "keywords": [day],
                }
            ],
            "top_urls": [f"https://example.com/{day}"],
            "keywords": [day],
            "learn": None,
            "sources": {"hn": {"count": 1, "error": None}},
        }
        (out_dir / f"{day}.json").write_text(
            json.dumps(issue, ensure_ascii=False), encoding="utf-8"
        )

    build_site(str(out_dir), str(pub_dir))
    feed_html = (pub_dir / "feed.html").read_text(encoding="utf-8")
    assert "https://example.com/2026-12-09" in feed_html
    assert "https://example.com/2026-12-08" in feed_html
    assert "https://example.com/2026-12-07" in feed_html
    assert "https://example.com/2026-12-06" not in feed_html


def test_site_builder_import_boundaries():
    """邊界：site_builder/ 不准 import llm、sources、cli、httpx。"""
    forbidden = {"llm", "sources", "cli", "httpx"}
    site_dir = PROJECT_ROOT / "site_builder"
    violations: list[str] = []

    for py_file in sorted(site_dir.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    if top in forbidden:
                        violations.append(f"{py_file.name}: {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".", 1)[0]
                if top in forbidden:
                    violations.append(f"{py_file.name}: {node.module}")

    assert violations == []


def test_cli_module_execution(tmp_path):
    """確認 python -m site_builder.build 可正常執行並產出網站。"""
    pub_dir = tmp_path / "cli_public"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "site_builder.build",
            "--output-dir",
            str(FIXTURES_DIR),
            "--public-dir",
            str(pub_dir),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert (pub_dir / "index.html").is_file()
    assert (pub_dir / "feed.html").is_file()
    assert (pub_dir / "archive.html").is_file()
