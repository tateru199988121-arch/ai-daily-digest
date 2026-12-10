from core.models import Item


def cap_per_source(items: list[Item], caps: dict[str, int]) -> list[Item]:
    keep = set(range(len(items)))
    for source, limit in caps.items():
        indices = [index for index, item in enumerate(items) if item.source == source]
        ranked = sorted(indices, key=lambda index: items[index].engagement, reverse=True)
        keep.difference_update(ranked[max(0, limit):])
    return [item for index, item in enumerate(items) if index in keep]
