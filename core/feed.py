"""每 30 分鐘快訊時間窗、篩新、轉換與合併（純計算，僅用標準庫與 core）。"""

from datetime import datetime, timedelta

from core.caps import cap_per_source
from core.dedupe import dedupe
from core.models import DigestEntry, Item
from core.timewindow import in_window
from core.urls import canonical_url

COLLECT_SPAN = timedelta(hours=24)
RETENTION = timedelta(hours=72)
FEED_CAPS = {"hf_papers": 10}


def feed_window(now: datetime) -> tuple[datetime, datetime]:
    """回傳半開區間 [now - 24h, now)。"""
    if now.utcoffset() is None:
        raise ValueError("now must include a timezone")
    return (now - COLLECT_SPAN, now)


def select_new(
    items: list[Item], existing_urls: set[str], now: datetime
) -> list[Item]:
    """依序去重、時間窗篩選、排除既有 canonical URL、單一來源上限。"""
    window = feed_window(now)
    deduped = dedupe(items)
    in_range = [item for item in deduped if in_window(item.published_at, window)]
    fresh = [
        item for item in in_range if canonical_url(item.url) not in existing_urls
    ]
    return cap_per_source(fresh, FEED_CAPS)


def entry_to_dict(
    entry: DigestEntry, item: Item, keywords: list[str]
) -> dict:
    """轉為與 digest_json 單筆 entry 相同結構的 dict。"""
    return {
        "title": entry.title,
        "summary": entry.summary,
        "url": entry.url,
        "category": entry.category,
        "score": entry.score,
        "source": item.source,
        "published_at": item.published_at.isoformat(),
        "keywords": list(keywords),
        "related": [
            {"url": url, "source": source}
            for url, source in entry.related
        ],
    }


def merge_feed(
    existing: list[dict], new: list[dict], now: datetime
) -> list[dict]:
    """合併既有與新快訊：canonical URL 去重（保留既有）、淘汰超過 72h、時間新到舊與高分優先。"""
    if now.utcoffset() is None:
        raise ValueError("now must include a timezone")
    cutoff = now - RETENTION

    seen_urls: set[str] = set()
    merged: list[dict] = []
    for entry in (*existing, *new):
        key = canonical_url(entry["url"])
        if key in seen_urls:
            continue
        seen_urls.add(key)
        merged.append(entry)

    kept: list[tuple[datetime, dict]] = []
    for entry in merged:
        published_at = datetime.fromisoformat(entry["published_at"])
        if published_at.utcoffset() is None:
            raise ValueError("published_at must include a timezone")
        if published_at >= cutoff:
            kept.append((published_at, entry))

    kept.sort(key=lambda pair: (pair[0], pair[1].get("score", 0)), reverse=True)
    return [entry for _, entry in kept]
