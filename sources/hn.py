from collections.abc import Callable
from datetime import datetime

from core.ai_filter import is_ai_related
from core.models import Item, ParseResult
from core.timewindow import parse_time

HN_SEARCH_URL = "https://hn.algolia.com/api/v1/search_by_date"


def parse_hn(payload: dict, min_points: int = 50) -> ParseResult:
    if not isinstance(payload, dict) or "hits" not in payload:
        return ParseResult([], 0)

    items: list[Item] = []
    skipped = 0
    for hit in payload.get("hits") or []:
        if not isinstance(hit, dict):
            skipped += 1
            continue
        title = hit.get("title")
        created_at = hit.get("created_at")
        object_id = hit.get("objectID")
        if not title or not created_at or not object_id:
            skipped += 1
            continue

        points = hit.get("points") or 0
        if points < min_points:
            continue

        try:
            published_at = parse_time(created_at)
        except ValueError:
            skipped += 1
            continue

        url = hit.get("url") or f"https://news.ycombinator.com/item?id={object_id}"
        num_comments = hit.get("num_comments") or 0
        items.append(
            Item(
                source="hn",
                url=url,
                title=title,
                published_at=published_at,
                author=hit.get("author") or "",
                engagement=points + num_comments,
            )
        )
    return ParseResult(items, skipped)


class HnSource:
    name = "hn"

    def __init__(
        self,
        http_get_json: Callable[[str, dict], dict | list],
        min_points: int = 50,
    ):
        self.http_get_json = http_get_json
        self.min_points = min_points

    def fetch(self, since: datetime) -> list[Item]:
        if since.utcoffset() is None:
            raise ValueError("since must include a timezone")
        params = {
            "tags": "story",
            "numericFilters": f"created_at_i>{int(since.timestamp())},points>={self.min_points}",
            "hitsPerPage": 200,
        }
        payload = self.http_get_json(HN_SEARCH_URL, params)
        parsed = parse_hn(payload, min_points=self.min_points)
        return [
            item
            for item in parsed.items
            if is_ai_related(item.title) and item.published_at >= since
        ]
