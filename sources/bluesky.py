"""Bluesky AI 研究者與開發者社群來源（官方免金鑰公開 AT Protocol API）。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
import os

from core.ai_filter import is_ai_related
from core.models import Item, ParseResult
from core.timewindow import parse_time

BSKY_AUTHOR_FEED_URL = "https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed"

DEFAULT_AI_HANDLES: tuple[str, ...] = (
    "simonwillison.net",
    "emollick.bsky.social",
    "hardmaru.bsky.social",
    "rasbt.bsky.social",
    "garymarcus.bsky.social",
)


def _post_web_url(handle: str, uri: str) -> str:
    rkey = uri.rsplit("/", 1)[-1] if "/" in uri else ""
    if not handle or not rkey:
        return ""
    return f"https://bsky.app/profile/{handle}/post/{rkey}"


def parse_bluesky_feed(payload: dict) -> ParseResult:
    items: list[Item] = []
    skipped = 0
    if not isinstance(payload, dict):
        return ParseResult([], 1)

    feed = payload.get("feed")
    if not isinstance(feed, list):
        return ParseResult([], 1)

    for entry in feed:
        if not isinstance(entry, dict):
            skipped += 1
            continue
        # 略過純轉推（reason 存在時非原創發言），只保留本人原創貼文
        if entry.get("reason") is not None:
            continue
        post = entry.get("post")
        if not isinstance(post, dict):
            skipped += 1
            continue
        author = post.get("author") if isinstance(post.get("author"), dict) else {}
        record = post.get("record") if isinstance(post.get("record"), dict) else {}
        handle = str(author.get("handle") or "").strip()
        uri = str(post.get("uri") or "").strip()
        created_at = record.get("createdAt")
        text = str(record.get("text") or "").strip()
        url = _post_web_url(handle, uri)
        if not url or not created_at or not text:
            skipped += 1
            continue
        try:
            published_at = parse_time(str(created_at))
        except ValueError:
            skipped += 1
            continue

        if not is_ai_related(text):
            continue

        likes = int(post.get("likeCount") or 0)
        reposts = int(post.get("repostCount") or 0)
        replies = int(post.get("replyCount") or 0)
        first_line = text.splitlines()[0].strip()
        title = first_line[:110] if first_line else text[:110]

        items.append(
            Item(
                source="bluesky",
                url=url,
                title=title,
                published_at=published_at,
                author=f"@{handle}",
                text_excerpt=text[:280],
                engagement=likes + reposts * 2 + replies,
            )
        )
    return ParseResult(items, skipped)


class BlueskyAiSource:
    name = "bluesky"

    def __init__(
        self,
        http_get_json: Callable[[str, dict], dict | list],
        *,
        handles: tuple[str, ...] | None = None,
        max_items: int = 8,
    ):
        self.http_get_json = http_get_json
        if handles is not None:
            self.handles = handles
        else:
            env_raw = os.environ.get("BLUESKY_HANDLES", "").strip()
            self.handles = (
                tuple(h.strip() for h in env_raw.split(",") if h.strip())
                if env_raw
                else DEFAULT_AI_HANDLES
            )
        self.max_items = max_items

    def fetch(self, since: datetime) -> list[Item]:
        if since.utcoffset() is None:
            raise ValueError("since must include a timezone")
        collected: list[Item] = []
        for handle in self.handles:
            try:
                payload = self.http_get_json(
                    BSKY_AUTHOR_FEED_URL,
                    {"actor": handle, "limit": 10, "filter": "posts_no_replies"},
                )
            except Exception:
                continue
            parsed = parse_bluesky_feed(payload)
            collected.extend(item for item in parsed.items if item.published_at >= since)
        collected.sort(key=lambda item: (item.engagement, item.published_at), reverse=True)
        return collected[: self.max_items]
