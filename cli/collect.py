from dataclasses import dataclass
from datetime import datetime

from core.models import Item


@dataclass(frozen=True)
class CollectResult:
    items: list[Item]
    counts: dict[str, int]
    errors: dict[str, str]


def collect(sources: list, since: datetime) -> CollectResult:
    items: list[Item] = []
    counts: dict[str, int] = {}
    errors: dict[str, str] = {}

    for source in sources:
        name = getattr(source, "name", None) or type(source).__name__
        try:
            fetched = source.fetch(since)
        except Exception as exc:
            errors[name] = f"{type(exc).__name__}: {exc}"
            counts[name] = 0
            continue
        items.extend(fetched)
        counts[name] = len(fetched)

    return CollectResult(items=items, counts=counts, errors=errors)
