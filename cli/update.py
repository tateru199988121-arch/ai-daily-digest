"""每 30 分鐘排程主入口：更新快訊、必要時產日報、重建網站。"""

import argparse
import os
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import cli.digest as digest_cli
from cli.feed import FEED_PATH, update_feed
from core.schedule import daily_due
from llm.agy import AgySummarizer
from llm.gemini import GeminiSummarizer, configure_logging
import site_builder.build as site_build
import site_builder.feeds as site_feeds
from store.digests import read_digest
from sources import http
from sources.registry import ALL_SOURCE_COUNT, CORE_SOURCE_COUNT, build_all_sources, build_sources

TAIPEI_TZ = ZoneInfo("Asia/Taipei")


def _existing_digest_dates(output_dir: Path, *, summarizer: str = "agy") -> set[date]:
    dates: set[date] = set()
    for json_path in output_dir.glob("*.json"):
        data = read_digest(json_path)
        if data is not None and (summarizer == "fake" or data.get("summarizer") != "fake"):
            dates.add(date.fromisoformat(data["date"]))
    return dates


def run_update(
    now: datetime,
    output_dir: Path,
    *,
    feed_fn,
    digest_fn,
    build_fn,
    summarizer: str = "agy",
) -> int:
    """依序執行快訊、必要時的今日日報、重建網站；前兩步失敗時印出並繼續。"""
    if now.utcoffset() is None:
        raise ValueError("now must include a timezone")

    failed = False

    try:
        feed_fn(now)
    except Exception as exc:
        print(f"快訊更新失敗：{type(exc).__name__}: {exc}")
        failed = True

    due_date = daily_due(now, _existing_digest_dates(Path(output_dir), summarizer=summarizer))
    if due_date is not None:
        try:
            digest_fn(due_date)
        except Exception as exc:
            print(f"日報產出失敗（{due_date.isoformat()}）：{type(exc).__name__}: {exc}")
            failed = True

    try:
        build_fn()
    except Exception as exc:
        print(f"網站建置失敗：{type(exc).__name__}: {exc}")
        failed = True

    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="更新快訊、必要時產出今日日報並重建網站")
    parser.add_argument(
        "--all-sources",
        action="store_true",
        help=f"啟用全部 {ALL_SOURCE_COUNT} 個免費 AI 資訊來源（預設為核心 {CORE_SOURCE_COUNT} 個）",
    )
    parser.add_argument(
        "--with-feeds",
        action="store_true",
        help="建置網站時同步產出 rss.xml、daily.xml、feed.json、sitemap.xml、robots.txt",
    )
    parser.add_argument(
        "--summarizer",
        choices=("agy", "gemini"),
        default="agy",
        help="摘要器（預設 agy；雲端 GitHub Actions 使用 gemini）",
    )
    parser.add_argument(
        "--site-url",
        default=os.environ.get("SITE_URL", site_feeds.DEFAULT_SITE_URL),
        help="公開網站根網址（搭配 --with-feeds 使用，預設讀 SITE_URL 環境變數）",
    )
    args = parser.parse_args(argv)
    if args.summarizer == "gemini":
        configure_logging()

    now = datetime.now(TAIPEI_TZ)

    def _feed(current: datetime) -> int:
        sources = (
            build_all_sources(http.get_text, http.get_json)
            if args.all_sources
            else build_sources(http.get_text, http.get_json)
        )
        summarizer = GeminiSummarizer() if args.summarizer == "gemini" else AgySummarizer()
        return update_feed(current, sources, summarizer, FEED_PATH)

    def _digest(issue_date: date) -> None:
        digest_argv = ["--date", issue_date.isoformat()]
        if args.all_sources:
            digest_argv.append("--all-sources")
        if args.summarizer != "agy":
            digest_argv.extend(["--summarizer", args.summarizer])
        code = digest_cli.main(digest_argv)
        if code != 0:
            raise RuntimeError(f"cli.digest 回傳非 0：{code}")

    def _build() -> list[str]:
        files = site_build.build_site()
        if args.with_feeds:
            files.extend(site_feeds.build_public_feeds(site_url=args.site_url))
        return files

    return run_update(
        now,
        Path("output"),
        feed_fn=_feed,
        digest_fn=_digest,
        build_fn=_build,
        summarizer=args.summarizer,
    )


if __name__ == "__main__":
    raise SystemExit(main())
