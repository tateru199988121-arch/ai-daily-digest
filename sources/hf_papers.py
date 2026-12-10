from collections.abc import Callable
from datetime import datetime

from core.models import Item, ParseResult
from core.timewindow import parse_time

HF_DAILY_PAPERS_URL = "https://huggingface.co/api/daily_papers"


def parse_daily_papers(payload: list) -> ParseResult:
    items: list[Item] = []
    skipped = 0
    for entry in payload:
        if not isinstance(entry, dict):
            skipped += 1
            continue
        paper = entry.get("paper")
        if not isinstance(paper, dict):
            skipped += 1
            continue
        paper_id = paper.get("id")
        title = paper.get("title")
        submitted_at = paper.get("submittedOnDailyAt")
        if not paper_id or not title or not submitted_at:
            skipped += 1
            continue
        try:
            published_at = parse_time(submitted_at)
        except ValueError:
            skipped += 1
            continue

        org = entry.get("organization")
        author = (org.get("fullname") or "") if isinstance(org, dict) else ""
        upvotes = paper.get("upvotes") or 0
        num_comments = entry.get("numComments") or 0
        items.append(
            Item(
                source="hf_papers",
                url=f"https://huggingface.co/papers/{paper_id}",
                title=title,
                published_at=published_at,
                author=author,
                text_excerpt=paper.get("summary") or "",
                engagement=upvotes + num_comments,
            )
        )
    return ParseResult(items, skipped)


class HfPapersSource:
    name = "hf_papers"

    def __init__(self, http_get_json: Callable[[str, dict], dict | list]):
        self.http_get_json = http_get_json

    def fetch(self, since: datetime) -> list[Item]:
        if since.utcoffset() is None:
            raise ValueError("since must include a timezone")
        payload = self.http_get_json(HF_DAILY_PAPERS_URL, {"limit": 100})
        parsed = parse_daily_papers(payload)
        return [item for item in parsed.items if item.published_at >= since]
