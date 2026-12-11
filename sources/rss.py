from collections.abc import Callable
from datetime import datetime
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

import feedparser

from core.ai_filter import is_ai_related
from core.models import Item, ParseResult
from core.timewindow import parse_time


def _parse_entry_time(raw_time: str, naive_tz: str | None) -> datetime:
    try:
        return parse_time(raw_time)
    except ValueError:
        if not naive_tz:
            raise
    try:
        dt = datetime.fromisoformat(raw_time)
    except ValueError:
        try:
            dt = parsedate_to_datetime(raw_time)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid time: {raw_time}") from exc
    if dt.utcoffset() is None:
        return dt.replace(tzinfo=ZoneInfo(naive_tz))
    return dt


def parse_feed(xml: str, source: str, naive_tz: str | None = None) -> ParseResult:
    items = []
    skipped = 0
    for entry in feedparser.parse(xml).entries:
        raw_time = entry.get("published") or entry.get("updated")
        if not entry.get("link") or not raw_time:
            skipped += 1
            continue
        try:
            published_at = _parse_entry_time(raw_time, naive_tz)
        except ValueError:
            skipped += 1
            continue
        items.append(
            Item(
                source=source,
                url=entry.link,
                title=entry.get("title", ""),
                published_at=published_at,
                author=entry.get("author", ""),
                text_excerpt=entry.get("summary", ""),
            )
        )
    return ParseResult(items, skipped)


class RssSource:
    def __init__(
        self,
        name: str,
        url: str,
        http_get_text: Callable[[str], str],
        naive_tz: str | None = None,
        ai_filter: bool = False,
        max_items: int | None = None,
    ):
        self.name = name
        self.url = url
        self.http_get_text = http_get_text
        self.naive_tz = naive_tz
        self.ai_filter = ai_filter
        self.max_items = max_items

    def fetch(self, since: datetime) -> list[Item]:
        if since.utcoffset() is None:
            raise ValueError("since must include a timezone")
        xml = self.http_get_text(self.url)
        parsed = parse_feed(xml, source=f"rss:{self.name}", naive_tz=self.naive_tz)
        items = [item for item in parsed.items if item.published_at >= since]
        if self.ai_filter:
            items = [
                item
                for item in items
                if is_ai_related(f"{item.title} {item.text_excerpt}")
            ]
        if self.max_items is not None and len(items) > self.max_items:
            items = sorted(items, key=lambda it: it.published_at, reverse=True)[
                : self.max_items
            ]
        return items
