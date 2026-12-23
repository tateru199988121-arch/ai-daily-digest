"""每 30 分鐘快訊增量更新 CLI。"""

import argparse
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from cli.collect import collect
from core.feed import entry_to_dict, feed_window, merge_feed, select_new
from core.urls import canonical_url
from llm.agy import AgySummarizer
from llm.gemini import GeminiSummarizer, configure_logging
from llm.summarizer import FakeSummarizer
from sources import http
from sources.registry import ALL_SOURCE_COUNT, CORE_SOURCE_COUNT, build_all_sources, build_sources

FEED_PATH = Path("output/feed/feed.json")
TAIPEI_TZ = ZoneInfo("Asia/Taipei")


def _load_existing(path: Path) -> dict:
    if not path.exists():
        return {"entries": []}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"快訊檔不是合法 JSON：{exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError("快訊檔 JSON 根層必須是物件")
    entries = raw.get("entries", [])
    if not isinstance(entries, list):
        raise ValueError("快訊檔 entries 必須是陣列")
    return raw


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        dir=path.parent, prefix=".feed_", suffix=".tmp"
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def update_feed(now: datetime, sources: list, summarizer, path: Path) -> int:
    """增量更新快訊檔：只摘要新項目；summarizer 失敗時絕不變動檔案。"""
    if now.utcoffset() is None:
        raise ValueError("now must include a timezone")
    feed_path = Path(path)
    existing = _load_existing(feed_path)
    existing_entries = existing.get("entries", [])

    window_start, _ = feed_window(now)
    collected = collect(sources, window_start)

    attempted_at = now.astimezone(TAIPEI_TZ).isoformat()
    successful = len(collected.counts) - len(collected.errors)
    sources_status = {
        name: {"count": count, "error": collected.errors.get(name)}
        for name, count in collected.counts.items()
    }
    if successful == 0:
        _atomic_write_json(feed_path, {
            **existing,
            "updated_at": existing.get("updated_at"),
            "attempted_at": attempted_at,
            "successful_sources": 0,
            "sources": sources_status,
        })
        raise RuntimeError(f"快訊擷取全部失敗（0/{len(sources)} 個來源成功）")

    existing_urls = {canonical_url(entry["url"]) for entry in existing_entries}
    new_items = select_new(collected.items, existing_urls, now)

    new_dicts: list[dict] = []
    if new_items:
        if hasattr(summarizer, "analyze"):
            analyses, _ = summarizer.analyze(new_items)
            new_dicts = [
                entry_to_dict(analysis.entry, item, analysis.keywords)
                for analysis, item in zip(analyses, new_items)
            ]
        else:
            for item in new_items:
                entry = summarizer.summarize(item)
                keywords = summarizer.extract_keywords(item)
                new_dicts.append(entry_to_dict(entry, item, keywords))

    merged_entries = merge_feed(existing_entries, new_dicts, now)
    payload = {
        "updated_at": attempted_at,
        "attempted_at": attempted_at,
        "successful_sources": successful,
        "entries": merged_entries,
        "sources": sources_status,
    }
    _atomic_write_json(feed_path, payload)
    return len(new_items)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="更新 AI 即時快訊")
    parser.add_argument(
        "--path",
        type=Path,
        default=FEED_PATH,
        help="快訊 JSON 輸出路徑（預設為 output/feed/feed.json）",
    )
    parser.add_argument(
        "--summarizer",
        choices=("agy", "gemini", "fake"),
        default="agy",
        help="摘要器（預設為 agy；失敗時不改用 fake）",
    )
    parser.add_argument(
        "--all-sources",
        action="store_true",
        help=f"啟用全部 {ALL_SOURCE_COUNT} 個免費 AI 資訊來源（預設為核心 {CORE_SOURCE_COUNT} 個）",
    )
    args = parser.parse_args(argv)
    if args.summarizer == "gemini":
        configure_logging()

    now = datetime.now(TAIPEI_TZ)
    sources = (
        build_all_sources(http.get_text, http.get_json)
        if args.all_sources
        else build_sources(http.get_text, http.get_json)
    )
    if args.summarizer == "agy":
        summarizer = AgySummarizer()
    elif args.summarizer == "gemini":
        summarizer = GeminiSummarizer()
    else:
        summarizer = FakeSummarizer()

    try:
        added = update_feed(now, sources, summarizer, args.path)
    except Exception as exc:
        print(f"快訊更新失敗：{type(exc).__name__}: {exc}")
        return 1

    print(f"{args.path} (+{added})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
