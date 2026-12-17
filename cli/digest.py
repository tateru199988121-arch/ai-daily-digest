import argparse
from collections.abc import Callable
import json
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

TAIPEI_TZ = ZoneInfo("Asia/Taipei")

from cli.collect import collect
from core.caps import cap_per_source
from core.dedupe import dedupe
from core.digest import render_digest
from core.digest_json import digest_to_dict
from core.events import merge_event_results
from core.models import Item
from core.timewindow import digest_window, in_window
from core.trending import count_keywords, rising_keywords
from llm.agy import AgySummarizer
from llm.gemini import GeminiSummarizer
from llm.summarizer import FakeSummarizer
from sources import http
from sources.registry import build_all_sources, build_sources


def _analyze_items(
    issue_date: date,
    items: list[Item],
    summarizer,
    prev7_keywords: dict[str, int],
):
    window = digest_window(issue_date)
    selected = [item for item in dedupe(items) if in_window(item.published_at, window)]
    selected = cap_per_source(selected, {"hf_papers": 10})
    links: dict[int, int] = {}
    if hasattr(summarizer, "analyze"):
        analyses, learn = summarizer.analyze(selected)
        entries = [analysis.entry for analysis in analyses]
        per_item = [analysis.keywords for analysis in analyses]
        links = {
            i: analysis.same_event_as
            for i, analysis in enumerate(analyses)
            if analysis.same_event_as is not None
        }
    else:
        entries = []
        per_item = []
        for item in selected:
            entries.append(summarizer.summarize(item))
            per_item.append(summarizer.extract_keywords(item))
        learn = summarizer.pick_learning(entries)
    merged_rows, learn = merge_event_results(selected, entries, per_item, learn, links)
    merged_keywords = [row[2] for row in merged_rows]
    keywords = rising_keywords(count_keywords(merged_keywords), prev7_keywords)
    return merged_rows, keywords, learn


def _render_analysis(issue_date, entries_with_meta, keywords, learn) -> str:
    ranked = sorted(
        entries_with_meta, key=lambda row: (row[0].score, row[1].published_at), reverse=True
    )
    return render_digest(issue_date, [row[0] for row in ranked], keywords, learn)


def digest_from_items(
    issue_date: date,
    items: list[Item],
    summarizer,
    prev7_keywords: dict[str, int],
) -> str:
    result = _analyze_items(issue_date, items, summarizer, prev7_keywords)
    return _render_analysis(issue_date, *result)


def build_digest(
    issue_date: date, sources: list, summarizer, prev7_keywords: dict[str, int]
) -> str:
    window_start, _ = digest_window(issue_date)
    collected = collect(sources, window_start)
    return digest_from_items(issue_date, collected.items, summarizer, prev7_keywords)


def _has_existing_fake_digest(json_path: Path) -> bool:
    if not json_path.is_file():
        return False
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
        return isinstance(data, dict) and data.get("summarizer") == "fake"
    except (OSError, ValueError):
        return False


def main(
    argv: list[str] | None = None,
    *,
    now_fn: Callable[[], datetime] | None = None,
) -> int:
    parser = argparse.ArgumentParser(description="產出 AI 每日日報")
    parser.add_argument(
        "--summarizer", choices=("agy", "gemini", "fake"), default="agy",
        help="摘要器（預設為 agy；失敗時改用 fake）",
    )
    parser.add_argument(
        "--date",
        default=None,
        help="日報日期 YYYY-MM-DD（預設為台灣時間今天）",
    )
    parser.add_argument(
        "--out",
        default="output",
        help="輸出資料夾（預設為 output）",
    )
    parser.add_argument(
        "--all-sources",
        action="store_true",
        help="使用全部 26 個 AI 資訊來源（含擴充 RSS、GitHub AI、HF 熱門模型）",
    )
    args = parser.parse_args(argv)

    raw_now = now_fn() if now_fn is not None else datetime.now(TAIPEI_TZ)
    if raw_now.tzinfo is None:
        raw_now = raw_now.replace(tzinfo=TAIPEI_TZ)
    current_now = raw_now.astimezone(TAIPEI_TZ)
    today = current_now.date()

    if args.date is None:
        issue_date = today
    else:
        issue_date = date.fromisoformat(args.date)

    sources = (
        build_all_sources(http.get_text, http.get_json)
        if args.all_sources
        else build_sources(http.get_text, http.get_json)
    )
    window_start, _ = digest_window(issue_date)
    collected = collect(sources, window_start)

    for name, count in collected.counts.items():
        if name in collected.errors:
            print(f"{name}: ERROR {collected.errors[name]}")
        else:
            print(f"{name}: {count}")

    if sources and len(collected.errors) == len(sources):
        return 1

    out_dir = Path(args.out)
    json_path = out_dir / f"{issue_date.isoformat()}.json"

    if args.summarizer in ("agy", "gemini"):
        try:
            summarizer_obj = AgySummarizer() if args.summarizer == "agy" else GeminiSummarizer()
            result = _analyze_items(issue_date, collected.items, summarizer_obj, {})
            used_summarizer = args.summarizer
        except Exception as exc:
            if (issue_date == today and current_now.hour < 12) or _has_existing_fake_digest(json_path):
                print(f"警告：{args.summarizer} 摘要失敗，不寫入檔案：{type(exc).__name__}: {exc}")
                return 1
            print(f"警告：{args.summarizer} 摘要失敗，改用 fake：{type(exc).__name__}: {exc}")
            result = _analyze_items(issue_date, collected.items, FakeSummarizer(), {})
            used_summarizer = "fake"
    else:
        result = _analyze_items(issue_date, collected.items, FakeSummarizer(), {})
        used_summarizer = "fake"

    content = _render_analysis(issue_date, *result)
    sources_status = {
        name: {"count": count, "error": collected.errors.get(name)}
        for name, count in collected.counts.items()
    }
    document = digest_to_dict(
        issue_date, *result, sources_status, current_now
    )
    document["summarizer"] = used_summarizer
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{issue_date.isoformat()}.md"
    out_path.write_text(content, encoding="utf-8")
    print(out_path)
    json_path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
