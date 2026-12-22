"""同一事件合併的純計算模組。"""

from typing import TypeGuard

from core.models import DigestEntry, Item

OFFICIAL_SOURCES = frozenset({
    "rss:openai",
    "rss:deepmind",
    "rss:google_ai",
    "rss:microsoft_ai",
    "rss:nvidia",
    "rss:huggingface",
    "rss:mistral",
})


def _valid_index(value: object, n: int) -> TypeGuard[int]:
    return type(value) is int and 0 <= value < n


def event_links(raw: dict, n: int) -> dict[int, int]:
    """從 LLM 原始回覆取出合法的 {id: same_event_as} 對應。"""
    if n <= 0 or not isinstance(raw, dict):
        return {}
    rows = raw.get("items")
    if not isinstance(rows, list):
        return {}

    links: dict[int, int] = {}
    seen_ids: set[int] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        item_id = row.get("id")
        if not _valid_index(item_id, n) or item_id in seen_ids:
            continue
        seen_ids.add(item_id)
        target = row.get("same_event_as")
        if _valid_index(target, n) and target != item_id:
            links[item_id] = target
    return links


def group_events(n: int, links: dict[int, int]) -> list[list[int]]:
    """將 links 視為無向連線做 union-find 分群；群組內與群組間皆由小到大排序。"""
    if n <= 0:
        return []

    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        if ra < rb:
            parent[rb] = ra
        else:
            parent[ra] = rb

    for src, dst in links.items():
        if _valid_index(src, n) and _valid_index(dst, n):
            union(src, dst)

    buckets: dict[int, list[int]] = {}
    for idx in range(n):
        root = find(idx)
        buckets.setdefault(root, []).append(idx)
    return list(buckets.values())


def source_priority(source: str) -> int:
    """來源代表優先度：官方部落格 0、其他 RSS 與 X 為 1、HN／HF Papers 與其他為 2。"""
    if source in OFFICIAL_SOURCES:
        return 0
    if source == "x" or source.startswith("rss:"):
        return 1
    return 2


def pick_representative(items: list[Item]) -> int:
    """挑出群組內代表條目的索引：source_priority 最小、同級取最早期、再同取索引小。"""
    if not items:
        raise ValueError("items must not be empty")
    return min(
        range(len(items)),
        key=lambda idx: (
            source_priority(items[idx].source),
            items[idx].published_at,
            idx,
        ),
    )


def merge_keywords(keyword_lists: list[list[str]], limit: int = 4) -> list[str]:
    """依序合併多則關鍵字並做不分大小寫去重，保留首次寫法，最多保留 limit 個。"""
    merged: list[str] = []
    seen: set[str] = set()
    for words in keyword_lists:
        for word in words:
            cleaned = word.strip() if isinstance(word, str) else ""
            if not cleaned:
                continue
            key = cleaned.casefold()
            if key in seen:
                continue
            seen.add(key)
            merged.append(cleaned)
            if len(merged) >= limit:
                return merged
    return merged


def merge_event_results(
    items: list[Item],
    entries: list[DigestEntry],
    per_item: list[list[str]],
    learn: DigestEntry | None,
    links: dict[int, int],
    learn_index: int | None = None,
) -> tuple[list[tuple[DigestEntry, Item, list[str]]], DigestEntry | None]:
    """依事件分群合併 entries、keywords，並修正被合併掉的 learn 指向代表。"""
    n = len(items)
    groups = group_events(n, links)
    merged_rows: list[tuple[DigestEntry, Item, list[str]]] = []
    index_to_merged: dict[int, DigestEntry] = {}

    for group in groups:
        group_items = [items[i] for i in group]
        rep_idx = group[pick_representative(group_items)]
        rep_entry = entries[rep_idx]
        rep_item = items[rep_idx]
        max_score = max(entries[i].score for i in group)
        related = tuple((items[i].url, items[i].source) for i in group if i != rep_idx)
        merged_entry = DigestEntry(
            title=rep_entry.title,
            summary=rep_entry.summary,
            url=rep_entry.url,
            category=rep_entry.category,
            score=max_score,
            related=related,
        )
        merged_kw = merge_keywords([per_item[i] for i in group], limit=4)
        merged_rows.append((merged_entry, rep_item, merged_kw))
        for i in group:
            index_to_merged[i] = merged_entry

    merged_learn = learn
    if learn is not None:
        orig_idx: int | None = None
        if learn_index is not None and _valid_index(learn_index, n):
            orig_idx = learn_index
        else:
            for idx, entry in enumerate(entries):
                if entry.url == learn.url:
                    orig_idx = idx
                    break
        if orig_idx is not None and orig_idx in index_to_merged:
            target = index_to_merged[orig_idx]
            orig_entry = entries[orig_idx]
            if learn.url != target.url or learn.score != target.score:
                summary = (
                    learn.summary
                    if learn.summary != orig_entry.summary
                    else target.summary
                )
                merged_learn = DigestEntry(
                    title=target.title,
                    summary=summary,
                    url=target.url,
                    category=target.category,
                    score=target.score,
                )

    return merged_rows, merged_learn
