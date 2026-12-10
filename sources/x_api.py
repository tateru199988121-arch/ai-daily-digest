from collections.abc import Callable
from datetime import datetime
from decimal import Decimal

from core.budget import posts_allowed, request_size
from core.models import Item, ParseResult
from core.timewindow import parse_time


def parse_x_response(payload: dict) -> ParseResult:
    usernames = {
        user["id"]: user["username"]
        for user in payload.get("includes", {}).get("users", [])
        if user.get("id") and user.get("username")
    }
    items = []
    skipped = 0
    for post in payload.get("data", []):
        username = usernames.get(post.get("author_id"))
        if not post.get("id") or not post.get("created_at") or not username:
            skipped += 1
            continue
        try:
            published_at = parse_time(post["created_at"])
        except ValueError:
            skipped += 1
            continue
        text = post.get("text", "")
        metrics = post.get("public_metrics", {})
        items.append(
            Item(
                source="x",
                url=f"https://x.com/{username}/status/{post['id']}",
                title=text[:100],
                published_at=published_at,
                author=f"@{username}",
                text_excerpt=text,
                engagement=sum(
                    metrics.get(name, 0)
                    for name in ("like_count", "retweet_count", "reply_count", "quote_count")
                ),
            )
        )
    return ParseResult(items, skipped)


class XApiSource:
    name = "x"

    def __init__(
        self,
        http_get: Callable[[str, dict], dict],
        list_id: str,
        month_spent: Decimal,
        today_spent: Decimal,
        monthly_budget: Decimal,
        price_per_post: Decimal,
        days_in_month: int,
    ):
        self.http_get = http_get
        self.list_id = list_id
        self.month_spent = month_spent
        self.today_spent = today_spent
        self.monthly_budget = monthly_budget
        self.price_per_post = price_per_post
        self.days_in_month = days_in_month

    def fetch(self, since: datetime) -> list[Item]:
        n = request_size(
            posts_allowed(
                self.month_spent,
                self.today_spent,
                self.monthly_budget,
                self.price_per_post,
                self.days_in_month,
            )
        )
        if n == 0:
            return []
        if since.utcoffset() is None:
            raise ValueError("since must include a timezone")
        params = {
            "max_results": n,
            "tweet.fields": "created_at,public_metrics,author_id",
            "expansions": "author_id",
            "user.fields": "username",
        }
        payload = self.http_get(f"https://api.x.com/2/lists/{self.list_id}/tweets", params)
        return [item for item in parse_x_response(payload).items if item.published_at >= since]
