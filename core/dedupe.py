from core.models import Item
from core.urls import canonical_url


def dedupe(items: list[Item]) -> list[Item]:
    earliest: dict[str, Item] = {}
    for item in items:
        key = canonical_url(item.url)
        if key not in earliest or item.published_at < earliest[key].published_at:
            earliest[key] = item
    return sorted(earliest.values(), key=lambda item: item.published_at)
