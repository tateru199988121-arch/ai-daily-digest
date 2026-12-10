"""GitHub 熱門 AI 開源專案來源（使用官方 Search API，免金鑰）。"""

from collections.abc import Callable
from datetime import datetime, timezone

from core.models import Item, ParseResult
from core.timewindow import parse_time

GITHUB_SEARCH_URL = "https://api.github.com/search/repositories"


def parse_github_ai(payload: dict) -> ParseResult:
    items: list[Item] = []
    skipped = 0
    if not isinstance(payload, dict):
        return ParseResult([], 1)

    raw_items = payload.get("items")
    if not isinstance(raw_items, list):
        return ParseResult([], 1)

    for repo in raw_items:
        if not isinstance(repo, dict):
            skipped += 1
            continue
        full_name = repo.get("full_name")
        html_url = repo.get("html_url")
        pushed_at = repo.get("pushed_at")
        if not full_name or not html_url or not pushed_at:
            skipped += 1
            continue
        try:
            published_at = parse_time(pushed_at)
        except ValueError:
            skipped += 1
            continue

        stars = repo.get("stargazers_count") or 0
        language = repo.get("language") or ""
        description = (repo.get("description") or "").strip()
        meta_parts = [f"★ {stars:,}"]
        if language:
            meta_parts.append(language)
        meta_prefix = f"[{' · '.join(meta_parts)}] "
        excerpt = (meta_prefix + description).strip()
        owner = repo.get("owner")
        author = (owner.get("login") or "") if isinstance(owner, dict) else ""

        items.append(
            Item(
                source="github_ai",
                url=html_url,
                title=f"GitHub 熱門 AI 專案：{full_name}",
                published_at=published_at,
                author=author,
                text_excerpt=excerpt,
                engagement=int(stars) if isinstance(stars, (int, float)) else 0,
            )
        )
    return ParseResult(items, skipped)


class GitHubAiSource:
    name = "github_ai"

    def __init__(
        self,
        http_get_json: Callable[[str, dict], dict | list],
        *,
        max_items: int = 5,
        min_stars: int = 500,
    ):
        self.http_get_json = http_get_json
        self.max_items = max_items
        self.min_stars = min_stars

    def fetch(self, since: datetime) -> list[Item]:
        if since.utcoffset() is None:
            raise ValueError("since must include a timezone")
        since_day = since.astimezone(timezone.utc).strftime("%Y-%m-%d")
        params = {
            "q": f"topic:ai stars:>={self.min_stars} pushed:>={since_day}",
            "sort": "stars",
            "order": "desc",
            "per_page": max(self.max_items * 2, 10),
        }
        payload = self.http_get_json(GITHUB_SEARCH_URL, params)
        parsed = parse_github_ai(payload)
        in_range = [item for item in parsed.items if item.published_at >= since]
        return in_range[: self.max_items]
