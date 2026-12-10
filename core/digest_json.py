from datetime import date, datetime
from zoneinfo import ZoneInfo

from core.models import DigestEntry, Item


def digest_to_dict(
    issue_date: date,
    entries_with_meta: list[tuple[DigestEntry, Item, list[str]]],
    keywords: list[str],
    learn: DigestEntry | None,
    sources_status: dict,
    generated_at: datetime,
) -> dict:
    if generated_at.utcoffset() is None:
        raise ValueError("generated_at must include a timezone")
    ranked = sorted(
        entries_with_meta,
        key=lambda row: (row[0].score, row[1].published_at),
        reverse=True,
    )
    entries = [
        {
            "title": entry.title,
            "summary": entry.summary,
            "url": entry.url,
            "category": entry.category,
            "score": entry.score,
            "source": item.source,
            "published_at": item.published_at.isoformat(),
            "keywords": list(item_keywords),
            "related": [
                {"url": url, "source": source}
                for url, source in entry.related
            ],
        }
        for entry, item, item_keywords in ranked
    ]
    learn_payload = (
        {
            "title": learn.title,
            "summary": learn.summary,
            "url": learn.url,
            "category": learn.category,
            "score": learn.score,
        }
        if learn is not None
        else None
    )
    return {
        "date": issue_date.isoformat(),
        "generated_at": generated_at.astimezone(ZoneInfo("Asia/Taipei")).isoformat(),
        "entries": entries,
        "top_urls": [entry["url"] for entry in entries[:3]],
        "keywords": list(keywords),
        "learn": learn_payload,
        "sources": {name: dict(status) for name, status in sources_status.items()},
    }
