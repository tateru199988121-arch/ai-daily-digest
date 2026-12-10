from dataclasses import dataclass

from core.models import DigestEntry, Item

CATEGORIES = ("新模型", "開發工具", "研究", "產業", "應用")


@dataclass(frozen=True)
class Analysis:
    entry: DigestEntry
    keywords: list[str]
    same_event_as: int | None = None


def _text(value, fallback: str) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else fallback


def _valid_id(value, count: int) -> bool:
    return type(value) is int and 0 <= value < count


def apply_llm_result(
    items: list[Item], raw: dict
) -> tuple[list[Analysis], DigestEntry | None]:
    by_id = {}
    rows = raw.get("items", [])
    if isinstance(rows, list):
        for row in rows:
            if not isinstance(row, dict):
                continue
            index = row.get("id")
            if _valid_id(index, len(items)) and index not in by_id:
                by_id[index] = row

    analyses = []
    for index, item in enumerate(items):
        row = by_id.get(index)
        if row is None:
            analyses.append(Analysis(
                DigestEntry(item.title, item.title, item.url, "產業", 1), []
            ))
            continue
        importance = row.get("importance")
        score = max(1, min(10, importance)) if type(importance) is int else 5
        category = row.get("category")
        keywords = row.get("keywords", [])
        keywords = (
            [word.strip() for word in keywords if isinstance(word, str) and word.strip()][:4]
            if isinstance(keywords, list) else []
        )
        raw_same_event = row.get("same_event_as")
        same_event_as = (
            raw_same_event
            if _valid_id(raw_same_event, len(items)) and raw_same_event != index
            else None
        )
        analyses.append(Analysis(
            DigestEntry(
                title=_text(row.get("title_zh"), item.title),
                summary=_text(row.get("summary_zh"), item.title),
                url=item.url,
                category=category if category in CATEGORIES else "產業",
                score=score,
            ),
            keywords,
            same_event_as,
        ))

    learn = raw.get("learn")
    if not isinstance(learn, dict) or not _valid_id(learn.get("id"), len(items)):
        return analyses, None
    entry = analyses[learn["id"]].entry
    return analyses, DigestEntry(
        entry.title, _text(learn.get("how"), entry.summary), entry.url,
        entry.category, entry.score,
    )
